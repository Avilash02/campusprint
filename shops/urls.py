from django.urls import path

from orders import views_shopkeeper as v

app_name = "shopkeeper"

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("summary.json", v.summary, name="summary"),
    path("availability/", v.update_availability, name="availability"),
    path("orders/<str:number>/", v.order_detail, name="order"),
    path("orders/<str:number>/<slug:action>/", v.order_action, name="action"),
    path("pricing/", v.pricing, name="pricing"),
    path("settings/", v.shop_settings, name="settings"),
]
