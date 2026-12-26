"""URL patterns for NetBox Arch Draw.io Export plugin."""

from django.urls import path
from . import views

urlpatterns = (
    path("", views.ArchDrawioExportView.as_view(), name="export"),
    path("rack-svg/", views.ArchRackSvgView.as_view(), name="rack_svg_site"),
    path("rack-svg/<int:rack_id>/", views.ArchRackSvgView.as_view(), name="rack_svg_single"),
)
