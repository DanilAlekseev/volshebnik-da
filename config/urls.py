from django.contrib import admin
from django.urls import path, include
urlpatterns = [path('admin/', admin.site.urls), path('', include('shop.urls'))]
handler404 = 'shop.views.missing'
