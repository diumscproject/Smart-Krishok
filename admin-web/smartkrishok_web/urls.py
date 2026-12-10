"""URL map. Note: /admin/ here is the Smart Krishok admin portal, NOT Django's built-in admin
(which is deliberately not installed: all onboarding goes through the backend API)."""
from django.urls import path

from portal import views_admin as a
from portal import views_common as c
from portal import views_dealer as d

urlpatterns = [
    path("", c.home, name="home"),
    path("login/", c.login_view, name="login"),
    path("logout/", c.logout_view, name="logout"),
    path("healthz", c.healthz, name="healthz"),
    path("demo/phone/", c.demo_phone, name="demo_phone"),

    # ---- administrator
    path("admin/", a.dashboard, name="admin_dashboard"),
    path("admin/zones/", a.zones, name="admin_zones"),
    path("admin/dealers/", a.dealers, name="admin_dealers"),
    path("admin/dealers/new/", a.dealer_new, name="admin_dealer_new"),
    path("admin/dealers/<int:dealer_id>/status/", a.dealer_status, name="admin_dealer_status"),
    path("admin/dealers/<int:dealer_id>/stock/", a.dealer_stock, name="admin_dealer_stock"),
    path("admin/farmers/", a.farmers, name="admin_farmers"),
    path("admin/farmers/new/", a.farmer_new, name="admin_farmer_new"),
    path("admin/farmers/<int:farmer_id>/", a.farmer_detail, name="admin_farmer"),
    path("admin/products/", a.products, name="admin_products"),
    path("admin/products/<int:product_id>/", a.product_update, name="admin_product_update"),
    path("admin/schemes/", a.schemes, name="admin_schemes"),
    path("admin/schemes/new/", a.scheme_new, name="admin_scheme_new"),
    path("admin/schemes/<int:scheme_id>/", a.scheme_detail, name="admin_scheme"),
    path("admin/orders/", a.orders, name="admin_orders"),
    path("admin/transactions/", a.transactions, name="admin_transactions"),
    path("admin/reconcile/", a.reconcile, name="admin_reconcile"),
    path("admin/audit/", a.audit, name="admin_audit"),
    path("admin/rejections/", a.rejections, name="admin_rejections"),
    path("admin/sms/", a.notifications, name="admin_sms"),

    # ---- dealer
    path("dealer/", d.dashboard, name="dealer_dashboard"),
    path("dealer/stock/", d.stock, name="dealer_stock"),
    path("dealer/orders/", d.orders, name="dealer_orders"),
    path("dealer/orders/<int:order_id>/", d.order_detail, name="dealer_order"),
    path("dealer/orders/<int:order_id>/otp/", d.order_otp, name="dealer_order_otp"),
    path("dealer/orders/<int:order_id>/pay/", d.order_pay, name="dealer_order_pay"),
    path("dealer/orders/<int:order_id>/fulfil/", d.order_fulfil, name="dealer_order_fulfil"),
    path("dealer/orders/<int:order_id>/cancel/", d.order_cancel, name="dealer_order_cancel"),
    path("dealer/sell/", d.sell_lookup, name="dealer_sell"),
    path("dealer/sell/<int:farmer_id>/", d.sell_order, name="dealer_sell_order"),
    path("dealer/notifications/", d.notifications, name="dealer_notifications"),
    path("dealer/settlement/", d.settlement, name="dealer_settlement"),
]
