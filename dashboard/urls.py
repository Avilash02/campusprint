from django.urls import path

from . import views
from . import views_admin as a

app_name = "dashboard"

urlpatterns = [
    path("", views.landing, name="landing"),
    path("s/<str:token>/", views.shop_qr, name="shop_qr"),
    path("dashboard/", views.home, name="home"),
    path("dashboard/unassigned/", views.unassigned, name="unassigned"),
    # Administrator portal
    path("manage/", a.admin_home, name="admin_home"),
    path("manage/shops/", a.shop_list, name="admin_shops"),
    path("manage/shops/new/", a.shop_form, name="admin_shop_new"),
    path("manage/shops/<int:pk>/", a.shop_form, name="admin_shop_edit"),
    path("manage/shops/<int:pk>/toggle/", a.shop_toggle, name="admin_shop_toggle"),
    path("manage/shops/<int:pk>/qr/", a.shop_qr_page, name="admin_shop_qr"),
    path("manage/shops/<int:pk>/qr.png", a.shop_qr_png, name="admin_shop_qr_png"),
    path("manage/shops/<int:pk>/qr/regenerate/", a.shop_qr_regenerate, name="admin_shop_qr_regenerate"),
    path("manage/qr/", a.central_qr_page, name="admin_central_qr"),
    path("manage/qr.png", a.central_qr_png, name="admin_central_qr_png"),
    path("manage/shopkeepers/new/", a.shopkeeper_create, name="admin_shopkeeper_new"),
    path("manage/shopkeepers/<int:pk>/assign/", a.shopkeeper_assign, name="admin_shopkeeper_assign"),
    path("manage/students/", a.student_list, name="admin_students"),
    path("manage/users/<int:pk>/toggle/", a.user_toggle_active, name="admin_user_toggle"),
    path("manage/orders/", a.order_list, name="admin_orders"),
    path("manage/orders/<str:number>/", a.order_detail, name="admin_order"),
    path("manage/complaints/", a.complaint_list, name="admin_complaints"),
    path("manage/complaints/<int:pk>/", a.complaint_detail, name="admin_complaint"),
]
