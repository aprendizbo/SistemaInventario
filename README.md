# Sistema de Inventario

Sistema web de gestión y control de inventario desarrollado con Python y Django, orientado a la administración de productos, auditoría, conteo físico y conciliación de existencias.

## Descripción

El Sistema de Inventario permite administrar productos, crear bases de inventario, realizar sesiones de conteo físico, registrar novedades y conciliar las cantidades contadas frente al stock teórico.

El sistema conserva la trazabilidad de las operaciones mediante registros de auditoría e historial de las bases conciliadas.

## Funcionalidades principales

- **Gestión de productos:** administración de códigos de barras, números de artículo, descripciones, precios y existencias teóricas.
- **Importación de productos:** carga de información mediante archivos Excel con la estructura establecida por el sistema.
- **Bases de inventario:** creación, administración y cierre de bases.
- **Sesiones de inventario:** gestión de sesiones y registro de conteos físicos.
- **Escaneo de productos:** lectura de códigos de barras y registro de cantidades contadas.
- **Conciliación:** comparación de existencias teóricas con cantidades contabilizadas y determinación de consensos.
- **Novedades:** registro y gestión de novedades relacionadas con el inventario.
- **Historial:** conservación de los resultados de las bases conciliadas.
- **Auditoría:** seguimiento de las operaciones realizadas por los usuarios.
- **Reportes y exportaciones:** consulta y exportación de resultados de conteos y conciliaciones a Excel.
- **Administración de usuarios:** gestión de los accesos al sistema.

## Tecnologías utilizadas

| Tecnología | Aplicación |
|---|---|
| Python | Lenguaje de programación |
| Django 5.2.17 | Framework backend |
| MariaDB | Sistema gestor de base de datos |
| HTML y CSS | Interfaz web |
| JavaScript | Interactividad de la interfaz |
| Tailwind CSS | Estilos de interfaz |
| django-import-export | Importación y exportación de datos |
| OpenPyXL | Procesamiento de archivos Excel |

## Estructura del proyecto

```text
SistemaInventario/
├── core/
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
├── inventario/
│   ├── migrations/
│   ├── models/
│   ├── views/
│   ├── templates/
│   ├── static/
│   ├── admin.py
│   ├── forms.py
│   ├── resources.py
│   ├── signals.py
│   ├── urls.py
│   └── utils.py
├── static/
├── respaldos/
├── manage.py
├── requirements.txt
└── README.md
```

## Requisitos

Para ejecutar el proyecto localmente se requiere:

- Python.
- MariaDB.
- Git.
- Un entorno virtual de Python.

## Instalación local

### 1. Clonar el repositorio

```bash
git clone https://github.com/aprendizbo/SistemaInventario.git
cd SistemaInventario
```

### 2. Crear un entorno virtual

En Windows:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 3. Instalar dependencias

```bash
pip install -r requirements.txt
```

### 4. Configurar las variables de entorno

Crear un archivo `.env` tomando como referencia `.env.example`.

Configurar los valores correspondientes al entorno local:

```dotenv
SECRET_KEY=coloca_una_clave_segura
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

DB_NAME=nombre_base_datos
DB_USER=usuario_mariadb
DB_PASSWORD=contrasena_mariadb
DB_HOST=127.0.0.1
DB_PORT=3306
```

**Importante:** utilizar credenciales propias del entorno. Nunca publicar el archivo `.env` ni compartir contraseñas reales.

### 5. Aplicar migraciones

```bash
python manage.py migrate
```

### 6. Crear un usuario administrador

```bash
python manage.py createsuperuser
```

### 7. Ejecutar el servidor

```bash
python manage.py runserver
```

Abrir en el navegador:

```text
http://127.0.0.1:8000/
```

## Migraciones de base de datos

El proyecto utiliza el sistema de migraciones de Django para administrar la evolución de sus modelos.

Consultar las migraciones:

```bash
python manage.py showmigrations inventario
```

Aplicar migraciones pendientes:

```bash
python manage.py migrate
```

Comprobar que los modelos estén sincronizados:

```bash
python manage.py makemigrations --check --dry-run
```

## Seguridad

- Las claves y credenciales se administran mediante variables de entorno.
- El archivo `.env` debe estar excluido del control de versiones.
- Las bases de datos locales y los respaldos deben protegerse y excluirse de Git.
- Para producción se deben configurar correctamente `DEBUG`, `ALLOWED_HOSTS`, HTTPS y las opciones de seguridad de Django.
- No se deben publicar datos reales de productos, usuarios o empleados.

## Estado del proyecto

Proyecto en desarrollo y mantenimiento continuo.

## Autoría

Desarrollo y mantenimiento del Sistema de Inventario.

**Repositorio:** https://github.com/aprendizbo/SistemaInventario