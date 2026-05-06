from django.contrib import admin
from .models import *

admin.site.register(SubscriptionPlan)
admin.site.register(UserSubscription)
admin.site.register(FamilyPlan)
admin.site.register(FamilyMember)
admin.site.register(FamilyPlanLog)
admin.site.register(RefundLog)
admin.site.register(PendingPlanChange)
