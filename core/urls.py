from django.urls import path, include
from django.shortcuts import redirect

urlpatterns = [
    path('inventario/', include('inventario.urls')),
    # Redirige la dirección principal al panel de selección de sesiones.
    path('', lambda request: redirect('inventario:panel_sesiones')),
]