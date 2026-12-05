from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User, OTPVerification
from .signals import grant_manager_permissions
from django.contrib.auth.models import Group

@admin.register(User)
class CustomUserAdmin(UserAdmin):
    ordering = ('phone',)
    list_display = ('phone', 'first_name', 'last_name', 'role', 'is_active', 'is_staff')
    fieldsets = ((None, {'fields': ('phone', 'password')}), ('Personal info', {'fields': ('first_name', 'last_name')}), ('Permissions', {'fields': ('role', 'is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}))
    add_fieldsets = ((None, {'classes': ('wide',), 'fields': ('phone', 'password1', 'password2', 'role')}),)
    search_fields = ('phone',)
    filter_horizontal = ('groups', 'user_permissions')

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if not request.user.is_superuser:
            queryset = queryset.filter(role=User.Role.CUSTOMER)
        return queryset

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            readonly.extend(("role", "is_staff", "is_superuser", "groups", "user_permissions"))
        return tuple(dict.fromkeys(readonly))

    def save_model(self, request, obj, form, change):
        obj.is_staff = bool(
            obj.is_superuser or obj.role in (User.Role.MANAGER, User.Role.BARBER)
        )
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        grant_manager_permissions(form.instance)


admin.site.register(OTPVerification)
admin.site.unregister(Group)