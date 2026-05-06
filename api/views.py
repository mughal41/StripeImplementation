import stripe
import datetime
from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.authentication import TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination
from rest_framework import status
from rest_framework.throttling import UserRateThrottle, AnonRateThrottle
from django.views.decorators.csrf import csrf_exempt

from .models import (
    SubscriptionPlan, UserSubscription, PendingPlanChange,
    FamilyPlan, FamilyMember, RefundLog, StripeEventLog
)
from .serializers import (
    SubscriptionPlanSerializer, UserSubscriptionSerializer,
    FamilyPlanSerializer, FamilyMemberSerializer
)
from .functions import (
    check_user_premium_access, generate_family_code, format_family_code,
    create_family_log, update_user_subscription_from_stripe,
    update_family_plan_from_stripe, send_custom_email
)

stripe.api_key = settings.STRIPE_SECRET_KEY

class CustomPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'

class StripeConfigAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            return JsonResponse({"message": "Stripe config", "data": {"status": "configured"}}, status=status.HTTP_200_OK)
        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)

class SetupPaymentSheetAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_scope = 'setup_payment_sheet'

    def post(self, request):
        try:
            user = request.user
            customer_id = None
            
            try:
                user_sub = user.subscription
                if user_sub.stripe_customer_id:
                    customer_id = user_sub.stripe_customer_id
                else:
                    customer = stripe.Customer.create(email=user.email.lower())
                    customer_id = customer.id
                    user_sub.stripe_customer_id = customer_id
                    user_sub.save()
            except UserSubscription.DoesNotExist:
                customer = stripe.Customer.create(email=user.email.lower())
                customer_id = customer.id
                UserSubscription.objects.create(user=user, stripe_customer_id=customer_id)

            ephemeral_key = stripe.EphemeralKey.create(
                customer=customer_id,
                stripe_version='2023-10-16',
            )
            setup_intent = stripe.SetupIntent.create(
                customer=customer_id,
                automatic_payment_methods={"enabled": True},
            )

            data = {
                "setupIntent": setup_intent.client_secret,
                "ephemeralKey": ephemeral_key.secret,
                "customer": customer_id,
            }
            return JsonResponse({"message": "Payment sheet setup successful", "data": data}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class CreateSubscriptionAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_scope = 'create_subscription'

    def post(self, request):
        try:
            plan_id = request.data.get('plan_id')
            if not plan_id:
                return JsonResponse({"message": "plan_id is required", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            try:
                plan = SubscriptionPlan.objects.get(id=plan_id)
            except SubscriptionPlan.DoesNotExist:
                return JsonResponse({"message": "Plan not found", "data": None}, status=status.HTTP_404_NOT_FOUND)

            user = request.user
            try:
                user_sub = user.subscription
                if not user_sub.stripe_customer_id:
                    customer = stripe.Customer.create(email=user.email.lower())
                    user_sub.stripe_customer_id = customer.id
                    user_sub.save()
            except UserSubscription.DoesNotExist:
                customer = stripe.Customer.create(email=user.email.lower())
                user_sub = UserSubscription.objects.create(user=user, stripe_customer_id=customer.id)

            # Early Conversion
            if user_sub.stripe_subscription_id and user_sub.status == 'trialing':
                sub = stripe.Subscription.modify(
                    user_sub.stripe_subscription_id,
                    trial_end="now",
                    proration_behavior="create_prorations"
                )
                user_sub.status = sub.status
                user_sub.save()
                return JsonResponse({
                    "message": "Early conversion successful",
                    "data": {"subscription_id": sub.id, "status": sub.status}
                }, status=status.HTTP_200_OK)

            if user_sub.stripe_subscription_id and user_sub.status in ['active', 'past_due']:
                return JsonResponse({"message": "Active subscription already exists", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            customer = stripe.Customer.retrieve(user_sub.stripe_customer_id)
            has_pm = customer.invoice_settings.default_payment_method is not None

            subscription_kwargs = {
                "customer": user_sub.stripe_customer_id,
                "items": [{"price": plan.stripe_price_id}],
                "expand": ["latest_invoice.payment_intent"],
            }

            if plan.trial_period_days > 0:
                subscription_kwargs["trial_period_days"] = plan.trial_period_days
                if not has_pm and plan.trial_requires_payment_method:
                    return JsonResponse({"message": "Payment method required for trial", "data": None}, status=status.HTTP_400_BAD_REQUEST)
                
                if not has_pm and not plan.trial_requires_payment_method:
                    subscription_kwargs["trial_settings"] = {
                        "end_behavior": {
                            "missing_payment_method": plan.missing_payment_method_behavior
                        }
                    }

            sub = stripe.Subscription.create(**subscription_kwargs)

            user_sub.stripe_subscription_id = sub.id
            user_sub.stripe_price_id = plan.stripe_price_id
            user_sub.status = sub.status
            if sub.trial_start:
                user_sub.trial_start = datetime.datetime.fromtimestamp(sub.trial_start, tz=datetime.timezone.utc)
            if sub.trial_end:
                user_sub.trial_end = datetime.datetime.fromtimestamp(sub.trial_end, tz=datetime.timezone.utc)
            user_sub.save()

            data = {
                "subscription_id": sub.id,
                "status": sub.status,
                "is_trial": sub.status == 'trialing'
            }
            return JsonResponse({"message": "Subscription created successfully", "data": data}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class UpdateSubscriptionAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            plan_id = request.data.get('plan_id')
            if not plan_id:
                return JsonResponse({"message": "plan_id is required", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            try:
                plan = SubscriptionPlan.objects.get(id=plan_id)
            except SubscriptionPlan.DoesNotExist:
                return JsonResponse({"message": "Plan not found", "data": None}, status=status.HTTP_404_NOT_FOUND)

            try:
                user_sub = request.user.subscription
                if not user_sub.stripe_subscription_id:
                    return JsonResponse({"message": "No active subscription", "data": None}, status=status.HTTP_400_BAD_REQUEST)
            except UserSubscription.DoesNotExist:
                return JsonResponse({"message": "No active subscription", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            sub = stripe.Subscription.retrieve(user_sub.stripe_subscription_id)
            sub_item_id = sub['items']['data'][0].id

            updated_sub = stripe.Subscription.modify(
                sub.id,
                items=[{"id": sub_item_id, "price": plan.stripe_price_id}],
                proration_behavior="create_prorations"
            )

            user_sub.stripe_price_id = plan.stripe_price_id
            user_sub.status = updated_sub.status
            user_sub.save()

            return JsonResponse({"message": "Subscription updated successfully", "data": {"status": updated_sub.status}}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class CancelSubscriptionAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            at_period_end = request.data.get('at_period_end', True)

            try:
                user_sub = request.user.subscription
                if not user_sub.stripe_subscription_id:
                    return JsonResponse({"message": "No active subscription", "data": None}, status=status.HTTP_400_BAD_REQUEST)
            except UserSubscription.DoesNotExist:
                return JsonResponse({"message": "No active subscription", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            if at_period_end:
                updated_sub = stripe.Subscription.modify(
                    user_sub.stripe_subscription_id,
                    cancel_at_period_end=True
                )
                user_sub.cancel_at_period_end = True
                user_sub.save()
                return JsonResponse({
                    "message": "Subscription scheduled to cancel at period end",
                    "data": {"access_until": updated_sub.current_period_end}
                }, status=status.HTTP_200_OK)
            else:
                stripe.Subscription.delete(user_sub.stripe_subscription_id)
                user_sub.status = 'canceled'
                user_sub.cancel_at_period_end = False
                user_sub.save()
                return JsonResponse({"message": "Subscription canceled immediately", "data": None}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class SubscriptionStatusAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            has_access = check_user_premium_access(request.user)
            return JsonResponse({"message": "Subscription status", "data": {"premium_access": has_access}}, status=status.HTTP_200_OK)
        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class AddPaymentMethodAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            payment_method_id = request.data.get('payment_method_id')
            if not payment_method_id:
                return JsonResponse({"message": "payment_method_id is required", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            try:
                user_sub = request.user.subscription
                if not user_sub.stripe_customer_id:
                    return JsonResponse({"message": "No Stripe customer found", "data": None}, status=status.HTTP_400_BAD_REQUEST)
            except UserSubscription.DoesNotExist:
                return JsonResponse({"message": "No Stripe customer found", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            stripe.PaymentMethod.attach(payment_method_id, customer=user_sub.stripe_customer_id)
            stripe.Customer.modify(
                user_sub.stripe_customer_id,
                invoice_settings={"default_payment_method": payment_method_id}
            )

            return JsonResponse({"message": "Payment method added", "data": None}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class UpdatePaymentMethodAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_scope = 'payment_method_update'

    def post(self, request):
        try:
            payment_method_id = request.data.get('payment_method_id')
            if not payment_method_id:
                return JsonResponse({"message": "payment_method_id is required", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            try:
                user_sub = request.user.subscription
                if not user_sub.stripe_customer_id:
                    return JsonResponse({"message": "No Stripe customer found", "data": None}, status=status.HTTP_400_BAD_REQUEST)
            except UserSubscription.DoesNotExist:
                return JsonResponse({"message": "No Stripe customer found", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            stripe.PaymentMethod.attach(payment_method_id, customer=user_sub.stripe_customer_id)
            stripe.Customer.modify(
                user_sub.stripe_customer_id,
                invoice_settings={"default_payment_method": payment_method_id}
            )
            
            invoices = stripe.Invoice.list(
                customer=user_sub.stripe_customer_id,
                status='past_due'
            )
            for inv in invoices.data:
                stripe.Invoice.pay(inv.id)

            return JsonResponse({"message": "Payment method updated", "data": None}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class RemovePaymentMethodAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def delete(self, request, payment_method_id):
        try:
            user_sub = request.user.subscription
            if not user_sub.stripe_customer_id:
                return JsonResponse({"message": "No Stripe customer found", "data": None}, status=status.HTTP_400_BAD_REQUEST)
            
            # BOLA Fix: Verify PM belongs to this customer
            pm = stripe.PaymentMethod.retrieve(payment_method_id)
            if pm.customer != user_sub.stripe_customer_id:
                return JsonResponse({"message": "Forbidden: This payment method does not belong to you", "data": None}, status=status.HTTP_403_FORBIDDEN)

            stripe.PaymentMethod.detach(payment_method_id)
            return JsonResponse({"message": "Payment method removed", "data": None}, status=status.HTTP_200_OK)
        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class CreateFamilySubscriptionAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            plan_id = request.data.get('plan_id')
            if not plan_id:
                return JsonResponse({"message": "plan_id is required", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            try:
                plan = SubscriptionPlan.objects.get(id=plan_id)
            except SubscriptionPlan.DoesNotExist:
                return JsonResponse({"message": "Plan not found", "data": None}, status=status.HTTP_404_NOT_FOUND)

            user = request.user
            customer_id = None
            try:
                user_sub = user.subscription
                if user_sub.stripe_customer_id:
                    customer_id = user_sub.stripe_customer_id
                else:
                    customer = stripe.Customer.create(email=user.email.lower())
                    customer_id = customer.id
                    user_sub.stripe_customer_id = customer_id
                    user_sub.save()
            except UserSubscription.DoesNotExist:
                customer = stripe.Customer.create(email=user.email.lower())
                customer_id = customer.id
                UserSubscription.objects.create(user=user, stripe_customer_id=customer_id)

            customer_obj = stripe.Customer.retrieve(customer_id)
            has_pm = customer_obj.invoice_settings.default_payment_method is not None

            subscription_kwargs = {
                "customer": customer_id,
                "items": [{"price": plan.stripe_price_id}],
                "expand": ["latest_invoice.payment_intent"],
                "metadata": {"plan_type": "family", "owner_user_id": user.id}
            }

            if plan.trial_period_days > 0:
                subscription_kwargs["trial_period_days"] = plan.trial_period_days
                if not has_pm and plan.trial_requires_payment_method:
                    return JsonResponse({"message": "Payment method required for trial", "data": None}, status=status.HTTP_400_BAD_REQUEST)
                if not has_pm and not plan.trial_requires_payment_method:
                    subscription_kwargs["trial_settings"] = {
                        "end_behavior": {
                            "missing_payment_method": plan.missing_payment_method_behavior
                        }
                    }

            sub = stripe.Subscription.create(**subscription_kwargs)

            family_plan = FamilyPlan.objects.create(
                owner=user,
                stripe_customer_id=customer_id,
                stripe_subscription_id=sub.id,
                stripe_price_id=plan.stripe_price_id,
                status=sub.status,
                access_allowed=sub.status in ['active', 'trialing'],
                max_members=settings.FAMILY_MEMBER_LIMIT,
                code=generate_family_code()
            )
            
            if sub.trial_start:
                family_plan.trial_start = datetime.datetime.fromtimestamp(sub.trial_start, tz=datetime.timezone.utc)
            if sub.trial_end:
                family_plan.trial_end = datetime.datetime.fromtimestamp(sub.trial_end, tz=datetime.timezone.utc)
            family_plan.save()

            create_family_log(family_plan, 'family_plan_created', performed_by=user, details={'subscription_id': sub.id})

            client_secret = None
            if sub.latest_invoice and sub.latest_invoice.payment_intent:
                client_secret = sub.latest_invoice.payment_intent.client_secret

            data = {
                "subscription_id": sub.id,
                "status": sub.status,
                "code": family_plan.code,
                "client_secret": client_secret
            }
            return JsonResponse({"message": "Family Subscription created successfully", "data": data}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class FamilyPlanDetailAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            user = request.user
            owned_plan = FamilyPlan.objects.filter(owner=user).first()
            if owned_plan:
                serializer = FamilyPlanSerializer(owned_plan)
                data = {"role": "owner", "plan": serializer.data}
                return JsonResponse({"message": "Family plan fetched", "data": data}, status=status.HTTP_200_OK)

            member = FamilyMember.objects.filter(user=user, status='active').first()
            if member:
                data = {
                    "role": "member",
                    "owner_email": member.family_plan.owner.email,
                    "status": member.status,
                    "access_allowed": member.family_plan.access_allowed,
                    "current_period_end": member.family_plan.current_period_end
                }
                return JsonResponse({"message": "Family membership fetched", "data": data}, status=status.HTTP_200_OK)

            return JsonResponse({"message": "No family plan associated", "data": None}, status=status.HTTP_404_NOT_FOUND)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class RedeemFamilyCodeAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_scope = 'family_redeem'

    @transaction.atomic
    def post(self, request):
        try:
            code = request.data.get('code')
            if not code:
                return JsonResponse({"message": "code is required", "data": None}, status=status.HTTP_400_BAD_REQUEST)
                
            code = format_family_code(code)
            user = request.user
            user_email = user.email.lower() # Normalize email

            try:
                family_plan = FamilyPlan.objects.select_for_update().get(code=code, code_is_active=True)
            except FamilyPlan.DoesNotExist:
                return JsonResponse({"message": "Invalid or inactive code", "data": None}, status=status.HTTP_400_BAD_REQUEST)
                
            if family_plan.owner == user:
                return JsonResponse({"message": "Owner cannot redeem their own code", "data": None}, status=status.HTTP_400_BAD_REQUEST)
                
            if not family_plan.access_allowed:
                return JsonResponse({"message": "Family plan is inactive", "data": None}, status=status.HTTP_400_BAD_REQUEST)
                
            if FamilyMember.objects.filter(family_plan=family_plan, user=user, status='active').exists():
                return JsonResponse({"message": "Already an active member", "data": None}, status=status.HTTP_400_BAD_REQUEST)
                
            if FamilyMember.objects.filter(family_plan=family_plan, email=user_email, status='active').exists():
                return JsonResponse({"message": "Email already registered to this plan", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            active_members_count = FamilyMember.objects.filter(family_plan=family_plan, status='active').count()
            if active_members_count >= family_plan.max_members:
                return JsonResponse({"message": "Member limit reached", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            if FamilyMember.objects.filter(user=user, status='active', family_plan__access_allowed=True).exists():
                return JsonResponse({"message": "Already active in another family plan", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            family_member, created = FamilyMember.objects.update_or_create(
                family_plan=family_plan,
                email=user_email,
                defaults={
                    'user': user,
                    'status': 'active',
                    'revoked_at': None,
                    'revoked_by': None
                }
            )

            create_family_log(family_plan, 'member_redeemed', performed_by=user, email=user_email, details={'member_id': family_member.id})

            data = {"member_status": "active", "access_allowed": family_plan.access_allowed}
            return JsonResponse({"message": "Code redeemed successfully", "data": data}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class FamilyMembersAPIView(APIView, CustomPagination):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            try:
                family_plan = FamilyPlan.objects.get(owner=request.user)
            except FamilyPlan.DoesNotExist:
                return JsonResponse({"message": "Family plan not found", "data": None}, status=status.HTTP_404_NOT_FOUND)

            members = family_plan.members.all().order_by('-created_at')
            result_page = self.paginate_queryset(members, request, view=self)
            serialized_data = FamilyMemberSerializer(result_page, many=True)
            return self.get_paginated_response(serialized_data.data)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class RevokeFamilyMemberAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            member_id = request.data.get('member_id')
            if not member_id:
                return JsonResponse({"message": "member_id is required", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            try:
                family_member = FamilyMember.objects.get(id=member_id, status='active')
            except FamilyMember.DoesNotExist:
                return JsonResponse({"message": "Active member not found", "data": None}, status=status.HTTP_404_NOT_FOUND)

            if family_member.family_plan.owner != request.user:
                return JsonResponse({"message": "Only owner can revoke members", "data": None}, status=status.HTTP_403_FORBIDDEN)

            family_member.status = 'revoked'
            family_member.revoked_at = timezone.now()
            family_member.revoked_by = request.user
            family_member.save()

            create_family_log(family_member.family_plan, 'member_revoked', performed_by=request.user, email=family_member.email, details={'member_id': family_member.id})

            return JsonResponse({"message": "Member revoked successfully", "data": None}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class LeaveFamilyPlanAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            memberships = FamilyMember.objects.filter(user=request.user, status='active')
            if not memberships.exists():
                return JsonResponse({"message": "Not an active member in any plan", "data": None}, status=status.HTTP_400_BAD_REQUEST)

            for family_member in memberships:
                family_member.status = 'left'
                family_member.save()
                create_family_log(family_member.family_plan, 'member_left', performed_by=request.user, email=family_member.email, details={'member_id': family_member.id})

            return JsonResponse({"message": "Successfully left the family plan", "data": None}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class RegenerateFamilyCodeAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_scope = 'code_regenerate'

    def post(self, request):
        try:
            try:
                family_plan = FamilyPlan.objects.get(owner=request.user, status__in=['active', 'trialing'])
            except FamilyPlan.DoesNotExist:
                return JsonResponse({"message": "Active family plan not found", "data": None}, status=status.HTTP_404_NOT_FOUND)

            old_code = family_plan.code
            family_plan.code = generate_family_code()
            family_plan.code_is_active = True
            family_plan.save()

            create_family_log(family_plan, 'code_regenerated', performed_by=request.user, details={'old_code': old_code, 'new_code': family_plan.code})

            return JsonResponse({"message": "Code regenerated", "data": {"code": family_plan.code}}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


class DisableFamilyCodeAPIView(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            try:
                family_plan = FamilyPlan.objects.get(owner=request.user, status__in=['active', 'trialing'])
            except FamilyPlan.DoesNotExist:
                return JsonResponse({"message": "Active family plan not found", "data": None}, status=status.HTTP_404_NOT_FOUND)

            family_plan.code_is_active = False
            family_plan.save()

            create_family_log(family_plan, 'code_disabled', performed_by=request.user)

            return JsonResponse({"message": "Code disabled", "data": None}, status=status.HTTP_200_OK)

        except Exception as e:
            print(f'{e}')
            return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_400_BAD_REQUEST)


@csrf_exempt
def stripe_webhook(request):
    try:
        payload = request.body
        sig_header = request.META.get('HTTP_STRIPE_SIGNATURE')
        
        try:
            event = stripe.Webhook.construct_event(
                payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
            )
        except ValueError as e:
            print(f'{e}')
            return JsonResponse({"message": "Invalid payload", "data": None}, status=status.HTTP_400_BAD_REQUEST)
        except stripe.error.SignatureVerificationError as e:
            print(f'{e}')
            return JsonResponse({"message": "Invalid signature", "data": None}, status=status.HTTP_400_BAD_REQUEST)

        # Idempotency Check
        event_id = event['id']
        existing_log = StripeEventLog.objects.filter(event_id=event_id).first()
        if existing_log and existing_log.status == 'processed':
            return JsonResponse({"message": "Event already processed", "data": None}, status=status.HTTP_200_OK)

        event_type = event['type']
        data_object = event['data']['object']

        # Create log (Initial status: processed, will update if fails)
        event_log, created = StripeEventLog.objects.get_or_create(
            event_id=event_id, 
            defaults={'event_type': event_type, 'status': 'processed'}
        )

        try:
            if event_type in ['customer.subscription.created', 'customer.subscription.updated', 'customer.subscription.deleted']:
                metadata = data_object.get('metadata', {})
                if metadata.get('plan_type') == 'family':
                    update_family_plan_from_stripe(data_object)
                else:
                    update_user_subscription_from_stripe(data_object, event_type)
                
                # Email logic (Example)
                if event_type == 'customer.subscription.deleted':
                    sub_id = data_object.get('id')
                    try:
                        user_sub = UserSubscription.objects.get(stripe_subscription_id=sub_id)
                        send_custom_email(user_sub.user.email, 'subscription_canceled')
                    except UserSubscription.DoesNotExist:
                        pass

            elif event_type == 'invoice.payment_succeeded':
                sub_id = data_object.get('subscription')
                if sub_id:
                    try:
                        family_plan = FamilyPlan.objects.get(stripe_subscription_id=sub_id)
                        family_plan.access_allowed = True
                        family_plan.save()
                        send_custom_email(family_plan.owner.email, 'payment_success')
                    except FamilyPlan.DoesNotExist:
                        try:
                            user_sub = UserSubscription.objects.get(stripe_subscription_id=sub_id)
                            user_sub.status = 'active'
                            user_sub.save()
                            send_custom_email(user_sub.user.email, 'payment_success')
                        except UserSubscription.DoesNotExist:
                            pass

            elif event_type == 'invoice.payment_failed':
                sub_id = data_object.get('subscription')
                if sub_id:
                    try:
                        family_plan = FamilyPlan.objects.get(stripe_subscription_id=sub_id)
                        family_plan.access_allowed = False
                        family_plan.save()
                        send_custom_email(family_plan.owner.email, 'payment_failed')
                    except FamilyPlan.DoesNotExist:
                        try:
                            user_sub = UserSubscription.objects.get(stripe_subscription_id=sub_id)
                            user_sub.status = 'past_due'
                            user_sub.save()
                            send_custom_email(user_sub.user.email, 'payment_failed')
                        except UserSubscription.DoesNotExist:
                            pass

            elif event_type == 'charge.refunded':
                pi_id = data_object.get('payment_intent')
                amount_refunded = data_object.get('amount_refunded')
                if pi_id:
                    RefundLog.objects.create(
                        payment_intent_id=pi_id,
                        amount=amount_refunded,
                        reason="charge.refunded webhook"
                    )

        except Exception as proc_error:
            event_log.status = 'failed'
            event_log.error_message = str(proc_error)
            event_log.save()
            return JsonResponse({"message": "Processing failed", "data": None}, status=status.HTTP_200_OK) # Return 200 to Stripe but log failure

        return JsonResponse({"message": "Success", "data": None}, status=status.HTTP_200_OK)

    except Exception as e:
        print(f'{e}')
        return JsonResponse({"message": "Something went wrong!", "data": None}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
