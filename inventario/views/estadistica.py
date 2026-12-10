from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from ..utils import bases_accesibles
from ..services.reportes.estadistica import (
    obtener_bases_elegibles,
    construir_datos_reporte,
    ReporteEstadisticoError,
)
from ..services.reportes.estadistica_excel import (
    generar_excel_estadistico,
    GeneracionExcelEstadisticoError,
)


@login_required
def seleccionar_bases_estadistica(request):
    """
    Selecciona bases cerradas y elegibles para generar
    un único libro Excel estadístico consolidado.
    """

    ids_accesibles = set(
        bases_accesibles(request.user).values_list("pk", flat=True)
    )

    bases = [
        base
        for base in obtener_bases_elegibles()
        if base.pk in ids_accesibles
    ]

    if request.method == "POST":
        seleccion = list(dict.fromkeys(
            valor.strip()
            for valor in request.POST.getlist("bases")
            if valor.strip()
        ))

        if not seleccion:
            messages.error(
                request,
                "Seleccione al menos una bodega para generar la estadística.",
            )
            return render(
                request,
                "inventario/seleccionar_bases_estadistica.html",
                {"bases": bases},
            )

        ids_permitidos = {str(base.pk) for base in bases}

        if any(base_id not in ids_permitidos for base_id in seleccion):
            messages.error(
                request,
                "Una o varias bases seleccionadas no están disponibles "
                "para su usuario. Actualice la p?gina.",
            )
            return render(
                request,
                "inventario/seleccionar_bases_estadistica.html",
                {"bases": bases},
            )

        try:
            # Servicio estadístico existente.
            reportes = construir_datos_reporte(seleccion)

            # Generador Excel existente: plantilla, f?rmulas y consolidado.
            archivo = generar_excel_estadistico(reportes)

            nombre = (
                "estadistica_inventarios_"
                f"{timezone.localdate():%Y%m%d}.xlsx"
            )

            respuesta = HttpResponse(
                archivo.getvalue(),
                content_type=(
                    "application/vnd.openxmlformats-officedocument."
                    "spreadsheetml.sheet"
                ),
            )
            respuesta["Content-Disposition"] = (
                f'attachment; filename="{nombre}"'
            )
            return respuesta

        except (
            ReporteEstadisticoError,
            GeneracionExcelEstadisticoError,
        ) as error:
            messages.error(request, str(error))

    return render(
        request,
        "inventario/seleccionar_bases_estadistica.html",
        {"bases": bases},
    )
