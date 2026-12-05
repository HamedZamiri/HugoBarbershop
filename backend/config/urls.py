from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from apps.accounts.views import (
    PhonePasswordLoginView, GoogleSignInView, GoogleAccountLinkView, RequestOTPView, RegisterView,
    ChangePasswordView, PasswordResetView, VerifyOTPView, PhoneChangeView, MeView, MeBarberPhotoView,
    ManagerUserListView, ManagerUserDetailView, ManagerUserStatusView,
    ManagerUserRoleView, ManagerBarberDeactivateView,
    ManagerBarberPhotoView, CustomerTokenRefreshView, CustomerLogoutView,
)
from apps.catalog.views import ServiceListView, ManagerServiceListCreateView, ManagerServiceDetailView
from apps.bookings.views import (
    AvailabilityView, AppointmentCreateView, MyAppointmentsView, PublicBarberListView,
    CustomerCancelAppointmentView, ManagerCancelAppointmentView,
    BookingReceiptSubmitView, BookingPaymentReceiptView,
    ManagerBookingPaymentsView, ManagerBookingPaymentReviewView,
    ManagerAppointmentsView, ProfileStatsView, ManagerAppointmentActionView, ManagerCancellationReasonView,
    ManagerManualAppointmentCreateView,
)
from apps.core.views import PublicSettingsView, ManagerPaymentGatewayListView, ManagerPaymentGatewayDetailView, ManagerBookingPaymentSettingsView, ManagerAmootSMSSettingsView, ManagerAmootSMSTestView, ManagerAmootSMSSendTestView, ManagerAmootSMSDeliveryView, ManagerAmootSMSDeliveryListView, ManagerSMSTemplateView, ManagerSMSCampaignCustomersView, ManagerSMSCampaignListCreateView, ManagerSMSCampaignDetailView
from apps.wallet.views import (
    WalletReceiptView, WalletTopUpRequestCreateView, WalletSummaryView,
    WalletTransactionsView, MyTopUpRequestsView,
    ManagerTopUpRequestsView, ManagerTopUpReviewView,
)

from apps.scheduling.views import (
    ManagerBusinessHoursView,
    ManagerBlockedPeriodListCreateView,
    ManagerBlockedPeriodDetailView,
)
urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/auth/login/", PhonePasswordLoginView.as_view()),
    path("api/v1/auth/google/", GoogleSignInView.as_view()),
    path("api/v1/auth/google/link/", GoogleAccountLinkView.as_view()),
    path("api/v1/auth/otp/request/", RequestOTPView.as_view()),
    path("api/v1/auth/otp/verify/", VerifyOTPView.as_view()),
    path("api/v1/auth/phone/change/", PhoneChangeView.as_view()),
    path("api/v1/auth/refresh/", TokenRefreshView.as_view()),
    path("api/v1/auth/customer/refresh/", CustomerTokenRefreshView.as_view()),
    path("api/v1/auth/customer/logout/", CustomerLogoutView.as_view()),
    path("api/v1/auth/me/", MeView.as_view()),
    path("api/v1/auth/me/photo/", MeBarberPhotoView.as_view()),
    path("api/v1/services/", ServiceListView.as_view()),
    path("api/v1/barbers/", PublicBarberListView.as_view()),
    path("api/v1/manager/services/", ManagerServiceListCreateView.as_view()),
    path("api/v1/manager/services/<int:pk>/", ManagerServiceDetailView.as_view()),
    path("api/v1/availability/", AvailabilityView.as_view()),
    path("api/v1/appointments/", AppointmentCreateView.as_view()),
    path("api/v1/appointments/mine/", MyAppointmentsView.as_view()),
    path("api/v1/appointments/<int:pk>/cancel/", CustomerCancelAppointmentView.as_view()),
    path("api/v1/manager/appointments/<int:pk>/cancel/", ManagerCancelAppointmentView.as_view()),
    path("api/v1/manager/appointments/manual/", ManagerManualAppointmentCreateView.as_view()),
    path("api/v1/manager/appointments/", ManagerAppointmentsView.as_view()),
    path("api/v1/profile/stats/", ProfileStatsView.as_view()),
    path("api/v1/manager/appointments/<int:pk>/action/", ManagerAppointmentActionView.as_view()),
    path("api/v1/manager/appointments/<int:pk>/cancellation-reason/", ManagerCancellationReasonView.as_view()),
    path("api/v1/appointments/<int:pk>/payment/receipt/", BookingReceiptSubmitView.as_view()),
    path("api/v1/booking-payment-attempts/<int:pk>/receipt/", BookingPaymentReceiptView.as_view()),
    path("api/v1/manager/booking-payments/", ManagerBookingPaymentsView.as_view()),
    path("api/v1/manager/booking-payments/<int:pk>/review/", ManagerBookingPaymentReviewView.as_view()),
    path("api/v1/manager/schedule/hours/", ManagerBusinessHoursView.as_view()),
    path("api/v1/manager/schedule/blocked-periods/", ManagerBlockedPeriodListCreateView.as_view()),
    path("api/v1/manager/schedule/blocked-periods/<int:pk>/", ManagerBlockedPeriodDetailView.as_view()),
    path("api/v1/settings/public/", PublicSettingsView.as_view()),
    path("api/v1/manager/booking-payment-settings/", ManagerBookingPaymentSettingsView.as_view()),
    path('api/v1/manager/payment-gateways/', ManagerPaymentGatewayListView.as_view()),
    path('api/v1/manager/payment-gateways/<int:pk>/', ManagerPaymentGatewayDetailView.as_view()),
    path("api/v1/manager/amoot-sms/", ManagerAmootSMSSettingsView.as_view()),
    path("api/v1/manager/amoot-sms/test/", ManagerAmootSMSTestView.as_view()),
    path("api/v1/manager/amoot-sms/send-test/", ManagerAmootSMSSendTestView.as_view()),
    path("api/v1/manager/amoot-sms/deliveries/", ManagerAmootSMSDeliveryListView.as_view()),
    path("api/v1/manager/sms/templates/", ManagerSMSTemplateView.as_view()),
    path("api/v1/manager/sms/templates/<str:event>/", ManagerSMSTemplateView.as_view()),
    path("api/v1/manager/sms/campaign-customers/", ManagerSMSCampaignCustomersView.as_view()),
    path("api/v1/manager/sms/campaigns/", ManagerSMSCampaignListCreateView.as_view()),
    path("api/v1/manager/sms/campaigns/<int:campaign_id>/", ManagerSMSCampaignDetailView.as_view()),
    path('api/v1/manager/amoot-sms/delivery/<int:message_id>/', ManagerAmootSMSDeliveryView.as_view()),
    path("api/v1/manager/users/", ManagerUserListView.as_view()),
    path("api/v1/manager/users/<int:pk>/detail/", ManagerUserDetailView.as_view()),
    path("api/v1/manager/users/<int:pk>/status/", ManagerUserStatusView.as_view()),
    path("api/v1/manager/users/<int:pk>/role/", ManagerUserRoleView.as_view()),
    path("api/v1/manager/users/<int:pk>/", ManagerBarberDeactivateView.as_view()),
    path("api/v1/manager/users/<int:pk>/photo/", ManagerBarberPhotoView.as_view()),
    path("api/v1/auth/register/", RegisterView.as_view()),
    path("api/v1/auth/password/change/", ChangePasswordView.as_view()),
    path("api/v1/auth/password/reset/", PasswordResetView.as_view()),
    path("api/v1/wallet/", WalletSummaryView.as_view()),
    path("api/v1/wallet/transactions/", WalletTransactionsView.as_view()),
    path("api/v1/wallet/topups/", WalletTopUpRequestCreateView.as_view()),
    path("api/v1/wallet/topups/mine/", MyTopUpRequestsView.as_view()),
    path("api/v1/wallet/topups/<int:pk>/receipt/", WalletReceiptView.as_view()),
    path("api/v1/manager/wallet/topups/", ManagerTopUpRequestsView.as_view()),
    path("api/v1/manager/wallet/topups/<int:pk>/review/", ManagerTopUpReviewView.as_view()),

]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
