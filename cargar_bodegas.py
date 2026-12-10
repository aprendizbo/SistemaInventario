from django.db import transaction
from inventario.models import Bodega

bodegas = [
    ("ALM", "ALMACEN"),
    ("AMP", "ALMACEN MUESTRAS PROYECTOS"),
    ("ATC", "ALMACEN DE TRANSITO CALI"),
    ("ATM", "ALMACEN DE TRANSITO MEDELLIN"),
    ("AXL", "BODEGA AUXILIAR LOGISTICA"),
    ("AXP", "BODEGA AUXILIAR PRODUCCION"),
    ("BAI", "BODEGA AUDITORIA INVENTARIOS"),
    ("BCB", "BODEGA COMPRAS BOCCHERINI"),
    ("BDC", "BODEGA ENSAMBLE DISCOS"),
    ("BED", "BODEGA ENSAMBLE DUCHAS"),
    ("BIN", "BODEGA INYECCION"),
    ("BMP", "BODEGA MATERIAL USO DE LA EMPRESA"),
    ("BMR", "BODEGA MATERIAL RECHAZADO"),
    ("BNF", "BODEGA NOVEDADES FALTANTES"),
    ("BOS", "BODEGA SINIESTROS"),
    ("BTC", "BODEGA TRANSITO CALIDAD"),
    ("BTP", "BODEGA EN TRANSITO PRODUCCION"),
    ("BVEND043", "VENTAS BOGOTA TECNICO 1"),
    ("BVEND044", "VENTAS BOGOTA TECNICO 2"),
    ("BVEND045", "VENTAS BOGOTA TECNICO 3"),
    ("BVEND046", "VENTAS BOGOTA TECNICO 4"),
    ("BVEND047", "VENTAS BOGOTA TECNICO 5"),
    ("BVEND048", "VENTAS BOGOTA TECNICO 6"),
    ("BVEND049", "VENTAS BOGOTA TECNICO 7"),
    ("BVEND050", "VENTAS BOGOTA TECNICO 8"),
    ("BVEND051", "VENTAS BOGOTA TECNICO 9"),
    ("BVEND052", "VENTAS MEDELLIN TECNICO 1"),
    ("BVEND053", "VENTAS MEDELLIN TECNICO 2"),
    ("BVEND054", "VENTAS MEDELLIN TECNICO 3"),
    ("BVEND055", "VENTAS CALI TECNICO 1"),
    ("BVEND056", "VENTAS CALI TECNICO 2"),
    ("CAC", "ASEO Y CAFETERIA"),
    ("CAL", "CALIDAD"),
    ("CDO", "DOTACION"),
    ("CMM", "CAMBIO MANO A MANO"),
    ("CMR", "MERCADEO POP"),
    ("CMT", "MANTENIMIENTO"),
    ("COM", "COMUNICACIONES"),
    ("CPA", "PAPELERIA"),
    ("CPR", "PRODUCCION CONSUMIBLES"),
    ("DEV", "DEVOLUCIONES"),
    ("EAS", "BODEGA EASY"),
    ("EDG", "ENSAMBLE DIAFRAGMAS"),
    ("EPP", "ELEMENTOS DE PROTECCIÓN"),
    ("EXP", "EXPORTACIONES"),
    ("EYT", "EMPAQUE Y TERMOSELLADO"),
    ("GFR", "BODEGA GARANTIAS FERRETERO"),
    ("GOT", "BODEGA GARANTIAS OUTLET"),
    ("GRB", "GARANTIA BOGOTA"),
    ("GRC", "GARANTIA CALI"),
    ("GRM", "GARANTIA MEDELLIN"),
    ("GRR", "GARANTIA REPUESTOS"),
    ("HOM", "BODEGA HOMECENTER"),
    ("MER", "MERCADEO"),
    ("MLF", "MERCADO LIBRE"),
    ("MNC", "BODEGA MATERIAL NO CONFORME"),
    ("MRP", "BODEGA MATERIAL RECHAZADO PRODUCCION"),
    ("MRS", "MAQUILA RESISTENCIAS"),
    ("MTI", "MATERIAL INSTALACION"),
    ("OCA", "OUTLET CALI"),
    ("OCS-A", "OUTLET COSTO A"),
    ("OCS-B", "OUTLET COSTO B"),
    ("OCS-C", "OUTLET COSTO C"),
    ("OCS-D", "OUTLET COSTO D"),
    ("OME", "OUTLET MEDELLIN"),
    ("OUT", "OUTLET BOGOTA"),
    ("OUT-A", "OUTLET A"),
    ("OUT-B", "OUTLET B"),
    ("OUT-C", "OUTLET C"),
    ("OUT-D", "OUTLET D"),
    ("PCK", "PICKING"),
    ("PFC", "PRECIO FERRETERO PUNTO DE VENTA CALI"),
    ("PFF", "PRECIO FERRETERO PUNTO VENTA FONTIBON"),
    ("PFM", "PRECIO FERRETERO PUNTO DE VENTA MEDELLIN"),
    ("PTR", "PRODUCTO TERMINADO"),
    ("PVB", "PUNTO DE VENTA BOGOTA"),
    ("PVC", "PUNTO DE VENTA CALI"),
    ("PVM", "PUNTO DE VENTA MEDELLIN"),
    ("WEB", "BODEGA VENTAS WEB"),
    ("ZNF", "ZONA FRANCA IMPORTACIONES"),
]

if len(bodegas) != 80 or len({sigla for sigla, nombre in bodegas}) != 80:
    raise ValueError("La lista no contiene exactamente 80 códigos únicos.")

creadas = 0
existentes = 0

with transaction.atomic():
    for sigla, nombre in bodegas:
        existente = Bodega.objects.filter(sigla__iexact=sigla).first()

        if existente:
            if existente.nombre != nombre:
                raise ValueError(
                    f"Conflicto en {sigla}: ya existe con el nombre "
                    f"'{existente.nombre}', no se modificó."
                )
            existentes += 1
            continue

        Bodega.objects.create(
            sigla=sigla,
            nombre=nombre,
            activa=True,
        )
        creadas += 1

print("CARGA FINALIZADA")
print(f"Bodegas creadas: {creadas}")
print(f"Bodegas que ya existían: {existentes}")
print(f"Total de bodegas: {Bodega.objects.count()}")
