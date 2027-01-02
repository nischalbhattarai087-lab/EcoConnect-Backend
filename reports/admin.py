from django.contrib import admin
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from items.request_rules import hide_item
from user.admin import block_user

from .models import Report

admin.site.site_header = 'EcoConnect admin'
admin.site.site_title = 'EcoConnect admin'
admin.site.index_title = 'Dashboard'
admin.site.index_template = 'reports/dashboard.html'


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    """Reports are read here and closed with the actions above the list."""

    list_display = ('id', 'reason', 'listing', 'person', 'details', 'status', 'created_at')
    list_filter = ('status', 'reason')
    list_select_related = ('item', 'reported_user')
    search_fields = ('details', 'item_title', 'reported_user__email', 'reporter__email')
    fields = ('reason', 'details', 'listing', 'person', 'reporter', 'created_at',
              'status', 'handled_by', 'handled_at')
    readonly_fields = fields
    actions = ('hide_listings', 'block_people', 'resolve', 'dismiss')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description='listing')
    def listing(self, report):
        if report.item is None:
            return f'{report.item_title} (deleted)' if report.item_title else '-'
        return format_html(
            '<a href="{}">{}</a>{}',
            reverse('admin:items_item_change', args=[report.item_id]), report.item.title,
            ' (hidden)' if report.item.is_hidden else '',
        )

    @admin.display(description='reported person')
    def person(self, report):
        return format_html(
            '<a href="{}">{}</a>{}',
            reverse('admin:auth_user_change', args=[report.reported_user_id]),
            report.reported_user.email or report.reported_user.username,
            '' if report.reported_user.is_active else ' (blocked)',
        )

    def _close(self, request, reports, status):
        for report in reports:
            report.status = status
            report.handled_by = request.user
            report.handled_at = timezone.now()
            report.save(update_fields=['status', 'handled_by', 'handled_at'])
            self.log_change(request, report, f'Marked as {status}.')

    @admin.action(description='Hide the reported listings and resolve', permissions=['change'])
    def hide_listings(self, request, queryset):
        if not request.user.has_perm('items.change_item'):
            return self.message_user(request, 'You are not allowed to hide listings.', 'error')
        reports = list(queryset.filter(status='open').exclude(item=None))
        for report in reports:
            hide_item(report.item_id)
        self._close(request, reports, 'resolved')
        self.message_user(request, f'{len(reports)} report(s) resolved, the listings are hidden.')

    @admin.action(description='Block the reported people and resolve', permissions=['change'])
    def block_people(self, request, queryset):
        if not request.user.has_perm('auth.change_user'):
            return self.message_user(request, 'You are not allowed to block people.', 'error')
        reports = [
            report for report in queryset.filter(status='open')
            if report.reported_user != request.user and block_user(report.reported_user)
        ]
        self._close(request, reports, 'resolved')
        self.message_user(request, f'{len(reports)} report(s) resolved, the people are blocked.')

    @admin.action(description='Mark as resolved', permissions=['change'])
    def resolve(self, request, queryset):
        reports = list(queryset.filter(status='open'))
        self._close(request, reports, 'resolved')
        self.message_user(request, f'{len(reports)} report(s) resolved.')

    @admin.action(description='Dismiss, nothing is wrong', permissions=['change'])
    def dismiss(self, request, queryset):
        reports = list(queryset.filter(status='open'))
        self._close(request, reports, 'dismissed')
        self.message_user(request, f'{len(reports)} report(s) dismissed.')
