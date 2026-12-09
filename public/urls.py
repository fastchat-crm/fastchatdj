from django.urls import path, re_path

from .view_acerade import acercade
from .view_changepass import changepass
from .view_registro import registro, reenviar_confirmacion, revisa_correo, verificar_correo
from .view_restaurar import restaurar
from .view_login import login_tienda, logout_tienda
from .view_recordarusername import recordarusername
from .view_terminoscondiciones import terminosycondiciones
from .view_quienessomos import quienessomos
from .view_eliminacion_datos import eliminacion_datos, eliminacion_estado, eliminacion_meta

urlpatterns = [
    # path('', index),
    re_path(r'^acercade/', acercade),
    re_path(r'^register/verificar/(?P<uidb64>[0-9A-Za-z_\-]+)/(?P<token>[0-9A-Za-z]{1,13}-[0-9A-Za-z]{1,32})/$',
            verificar_correo),
    path('register/revisa-tu-correo/', revisa_correo),
    path('register/reenviar-confirmacion/', reenviar_confirmacion),
    re_path(r'^register/', registro),
    re_path(r'^login/', login_tienda),
    re_path(r'^logout/', logout_tienda),
    re_path(r'^restorepass/', restaurar),
    re_path(r'^restoreusername/', recordarusername),
    re_path(r'^changepass/', changepass),
    path('privacidad/', terminosycondiciones),
    path('terminosycondiciones/', terminosycondiciones),
    path('eliminacion-de-datos/', eliminacion_datos),
    path('eliminacion-de-datos/meta/', eliminacion_meta),
    path('eliminacion-de-datos/estado/<str:codigo>/', eliminacion_estado),
    path('quienes-somos/', quienessomos),

]
