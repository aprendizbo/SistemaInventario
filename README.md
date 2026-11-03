# Sistema de Inventario

Sistema web de gestión y control de inventario desarrollado con **Python y Django**, orientado a administrar productos, ubicaciones, movimientos y procesos de inventario mediante una plataforma centralizada.

## Descripción

El Sistema de Inventario permite gestionar la información de los productos y realizar operaciones de control, seguimiento y conciliación de existencias. Su arquitectura modular facilita la administración de los diferentes procesos y la trazabilidad de las operaciones realizadas.

## Funcionalidades principales

- **Gestión de productos:** administración de códigos de barras, números de artículo, descripciones, precios y existencias teóricas.
- **Gestión de ubicaciones:** organización de productos según sus ubicaciones físicas.
- **Bases de inventario:** creación, administración y cierre de bases de inventario.
- **Sesiones de inventario:** gestión de sesiones y registro de conteos.
- **Conciliación:** comparación de existencias teóricas y cantidades contabilizadas.
- **Entradas y salidas:** registro y seguimiento de movimientos de inventario.
- **Transferencias:** administración de movimientos entre ubicaciones.
- **Novedades:** registro y gestión de novedades relacionadas con el inventario.
- **Historial:** conservación de información histórica de productos y operaciones.
- **Auditoría:** seguimiento de las operaciones realizadas en el sistema.
- **Reportes:** consulta y exportación de información del inventario.

## Tecnologías utilizadas

| Tecnología | Aplicación |
|---|---|
| Python 3.12 | Lenguaje de programación |
| Django 5.2.17 | Framework backend |
| MySQL | Sistema gestor de base de datos |
| Gunicorn 23 | Servidor de aplicaciones |
| Docker | Contenerización |
| HTML y CSS | Interfaz web |
| JavaScript | Interactividad de la interfaz |
| Tailwind CSS | Estilos de interfaz |
| django-import-export | Importación y exportación de datos |
| Pandas y OpenPyXL | Procesamiento de archivos Excel |
| QRCode | Generación de códigos QR |

## Estructura del proyecto

```text
SistemaInventario/
│
├── core/
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
│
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
│
├── auditoria/
│   ├── migrations/
│   ├── models.py
│   ├── admin.py
│   └── apps.py
│
├── static/
├── Dockerfile
├── .dockerignore
├── .env.example
├── .gitignore
├── manage.py
├── requirements.txt
└── README.md
```

## Requisitos

Para ejecutar el proyecto localmente se requiere:

- Python 3.12.
- MySQL.
- Git.
- Un entorno virtual de Python.

Para la ejecución mediante contenedores:

- Docker Desktop o Docker Engine.
- Un servidor MySQL accesible desde el contenedor.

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
DB_USER=usuario_mysql
DB_PASSWORD=contrasena_mysql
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

## Ejecución con Docker

El proyecto incluye un `Dockerfile` para construir una imagen de la aplicación y ejecutar Django mediante Gunicorn.

### 1. Construir la imagen

```bash
docker build -t sistema-inventario:prueba .
```

### 2. Ejecutar el contenedor

Si MySQL está instalado directamente en Windows y el contenedor debe conectarse a ese servidor:

```powershell
docker run --rm --env-file .env -e DB_HOST=host.docker.internal -p 8004:8000 sistema-inventario:prueba
```

Acceder desde el navegador:

```text
http://localhost:8004/
```

### Configuración de conexión MySQL

Cuando Django se ejecuta dentro de Docker, `127.0.0.1` hace referencia al propio contenedor.

En el entorno de prueba con MySQL instalado en Windows se verificó la conexión utilizando:

```dotenv
DB_HOST=host.docker.internal
```

Este valor corresponde a la arquitectura de prueba local. En otros entornos debe configurarse la dirección o el nombre del servicio donde se encuentre MySQL.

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
- El archivo `.env` está excluido del control de versiones.
- Las bases de datos locales y los respaldos están excluidos de Git.
- Para producción se deben configurar correctamente `DEBUG`, `ALLOWED_HOSTS`, HTTPS y las opciones de seguridad de Django.
- No se deben publicar datos reales de productos, usuarios o empleados.

## Estado del proyecto

Proyecto en desarrollo y mantenimiento continuo.

## Autoría

Desarrollo y mantenimiento del Sistema de Inventario.

**Repositorio:** https://github.com/aprendizbo/SistemaInventario
