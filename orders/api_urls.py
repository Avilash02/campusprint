from django.urls import path

from . import api

app_name = "api"

urlpatterns = [
    path("orders/<str:number>/status/", api.order_status, name="order_status"),
    path("shops/", api.shop_list, name="shops"),
]
