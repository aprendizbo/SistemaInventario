from django import forms
from django.core.validators import MaxValueValidator

from .models import Producto, BaseProducto
from .services.conteos import MAX_CANTIDAD


def _configurar_limite_stock(formulario):
    campo = formulario.fields['stock_teorico']
    campo.max_value = MAX_CANTIDAD

    if not any(
        isinstance(validador, MaxValueValidator)
        and validador.limit_value == MAX_CANTIDAD
        for validador in campo.validators
    ):
        campo.validators.append(MaxValueValidator(MAX_CANTIDAD))

    campo.widget.attrs['min'] = '0'
    campo.widget.attrs['max'] = str(MAX_CANTIDAD)


class ProductoForm(forms.ModelForm):
    """
    Formulario para administrar el catálogo maestro.

    El catálogo maestro solo administra:
    código de barras, referencia y descripción.
    El stock y el costo pertenecen a cada subbase.
    """

    class Meta:
        model = Producto
        fields = [
            'codigo_barras',
            'numero_articulo',
            'descripcion',
        ]
        widgets = {
            'codigo_barras': forms.TextInput(attrs={
                'class': 'w-full bg-slate-50 border border-slate-300 text-slate-900 text-sm rounded-lg focus:ring-boccherini-blue focus:border-boccherini-blue block p-2.5',
                'placeholder': 'Ej. 770123456789'
            }),
            'numero_articulo': forms.TextInput(attrs={
                'class': 'w-full bg-slate-50 border border-slate-300 text-slate-900 text-sm rounded-lg focus:ring-boccherini-blue focus:border-boccherini-blue block p-2.5',
                'placeholder': 'Referencia'
            }),
            'descripcion': forms.TextInput(attrs={
                'class': 'w-full bg-slate-50 border border-slate-300 text-slate-900 text-sm rounded-lg focus:ring-boccherini-blue focus:border-boccherini-blue block p-2.5',
                'placeholder': 'Descripción'
            }),
        }

    def clean_codigo_barras(self):
        codigo = self.cleaned_data.get('codigo_barras', '').strip()

        if not codigo:
            raise forms.ValidationError(
                'El código de barras es obligatorio.'
            )

        productos = Producto.objects.filter(
            codigo_barras=codigo,
            estado='ACTIVO'
        )

        if self.instance and self.instance.pk:
            productos = productos.exclude(pk=self.instance.pk)

        if productos.exists():
            raise forms.ValidationError(
                'Ya existe un producto activo con este código de barras.'
            )

        return codigo


class BaseProductoForm(forms.ModelForm):
    """
    Formulario para modificar los datos particulares de un producto
    asociado a una subbase.

    No modifica el producto maestro.
    """

    class Meta:
        model = BaseProducto
        fields = [
            'codigo_barras',
            'numero_articulo',
            'descripcion',
            'stock_teorico',
            'precio_articulo',
        ]
        widgets = {
            'codigo_barras': forms.TextInput(attrs={
                'class': 'w-full bg-slate-50 border border-slate-300 text-slate-900 text-sm rounded-lg focus:ring-boccherini-blue focus:border-boccherini-blue block p-2.5',
                'placeholder': 'Ej. 770123456789'
            }),
            'numero_articulo': forms.TextInput(attrs={
                'class': 'w-full bg-slate-50 border border-slate-300 text-slate-900 text-sm rounded-lg focus:ring-boccherini-blue focus:border-boccherini-blue block p-2.5',
                'placeholder': 'Referencia'
            }),
            'descripcion': forms.TextInput(attrs={
                'class': 'w-full bg-slate-50 border border-slate-300 text-slate-900 text-sm rounded-lg focus:ring-boccherini-blue focus:border-boccherini-blue block p-2.5',
                'placeholder': 'Descripción'
            }),
            'stock_teorico': forms.NumberInput(attrs={
                'class': 'w-full bg-slate-50 border border-slate-300 text-slate-900 text-sm rounded-lg focus:ring-boccherini-blue focus:border-boccherini-blue block p-2.5',
                'placeholder': 'Stock'
            }),
            'precio_articulo': forms.NumberInput(attrs={
                'class': 'w-full bg-slate-50 border border-slate-300 text-slate-900 text-sm rounded-lg focus:ring-boccherini-blue focus:border-boccherini-blue block p-2.5',
                'placeholder': 'Costo',
                'step': '0.0001',
                'min': '0',
            }),
        }

    def __init__(self, *args, subbase=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.subbase = subbase
        _configurar_limite_stock(self)

    def clean_codigo_barras(self):
        codigo = self.cleaned_data.get('codigo_barras', '').strip()

        if not codigo:
            raise forms.ValidationError(
                'El código de barras es obligatorio.'
            )

        if self.subbase is None:
            raise forms.ValidationError(
                'No se pudo determinar la subbase del inventario.'
            )

        asociaciones = BaseProducto.objects.filter(
            subbase=self.subbase,
            codigo_barras=codigo
        )

        if self.instance and self.instance.pk:
            asociaciones = asociaciones.exclude(pk=self.instance.pk)

        if asociaciones.exists():
            raise forms.ValidationError(
                'Este código de barras ya existe en esta subbase.'
            )

        if not Producto.objects.filter(
            codigo_barras=codigo,
            estado='ACTIVO',
        ).exists():
            raise forms.ValidationError(
                'Este código no existe en la Base General de Productos '
                'o se encuentra archivado. Solicite su registro al administrador.'
            )

        return codigo