<div align="center">

# ApruebaYA

<strong>Plataforma web de tutorías académicas y simulacros de examen para estudiantes universitarios de Ecuador</strong>

<p>
  <a href="https://subjectsupport-latammvp-production.up.railway.app/"><img src="https://img.shields.io/badge/DEMO%20EN%20VIVO-subjectsupport--latammvp--production.up.railway.app-C4302B?style=for-the-badge&logo=railway&logoColor=white" alt="Demo en vivo"></a>
</p>

<p>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12"></a>
  <a href="https://www.djangoproject.com/"><img src="https://img.shields.io/badge/Django-5.2.8-092E20?logo=django&logoColor=white" alt="Django 5.2.8"></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white" alt="FastAPI 0.115"></a>
  <a href="https://www.postgresql.org/"><img src="https://img.shields.io/badge/PostgreSQL-Producción-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL"></a>
  <a href="https://getbootstrap.com/"><img src="https://img.shields.io/badge/Bootstrap-5-7952B3?logo=bootstrap&logoColor=white" alt="Bootstrap 5"></a>
  <a href="https://railway.app/"><img src="https://img.shields.io/badge/Deploy-Railway-0B0D0E?logo=railway&logoColor=white" alt="Railway Deploy"></a>
</p>

<p>
<<<<<<< HEAD
  <img src="https://img.shields.io/badge/Estado-Completado-green" alt="Estado: completado">
=======
  <img src="https://img.shields.io/badge/Estado-En%20desarrollo-yellow" alt="Estado: en desarrollo">
>>>>>>> 4380e8862c08052d6f77557f7c80ad7659926d3c
  <img src="https://img.shields.io/badge/Licencia-Uso%20académico-lightgrey" alt="Licencia de uso académico">
</p>

</div>

---

## Tabla de contenidos

- [ApruebaYA](#apruebaya)
  - [Tabla de contenidos](#tabla-de-contenidos)
  - [Descripción](#descripción)
  - [Características](#características)
  - [Tecnologías](#tecnologías)
  - [Requisitos](#requisitos)
  - [Instalación](#instalación)
    - [Variables de entorno](#variables-de-entorno)
    - [Despliegue en Railway](#despliegue-en-railway)
  - [Uso](#uso)
  - [Estructura del proyecto](#estructura-del-proyecto)
  - [Pruebas](#pruebas)
  - [Contribución](#contribución)
  - [Licencia](#licencia)

---

## Descripción

<<<<<<< HEAD
> **Demo en vivo:** [subjectsupport-latammvp-production.up.railway.app](https://subjectsupport-latammvp-production.up.railway.app/)
=======

>>>>>>> 4380e8862c08052d6f77557f7c80ad7659926d3c

**ApruebaYA** es una plataforma web que conecta a estudiantes universitarios ecuatorianos con tutores académicos calificados, permitiendo agendar clases en línea y generar simulacros de examen personalizados a partir del material visto en cada sesión.

El proyecto es el **estudio de caso desarrollado como trabajo de titulación**, y su objetivo es demostrar, mediante un sistema funcional, cómo la combinación de tutorías en video y evaluación asistida por inteligencia artificial puede reforzar el aprendizaje de un estudiante después de cada clase.

El flujo general de uso es el siguiente:

1. El estudiante busca un tutor por nombre, materia o área de conocimiento.
2. Solicita una clase indicando fecha, hora, duración y, opcionalmente, material de estudio.
3. El tutor acepta o rechaza la solicitud y comparte el enlace de videoconferencia.
4. Tras la sesión, el tutor puede generar un simulacro de examen (diagnóstico o de refuerzo) a partir del material de la clase; el contenido lo genera un servicio de inteligencia artificial y el tutor lo revisa antes de publicarlo al estudiante.
5. El cobro de la clase se registra en el módulo de pagos, que simula la retención y liberación de fondos entre plataforma y tutor.

El acceso a la plataforma está restringido geográficamente a Ecuador: el sistema detecta la ubicación del usuario a partir de su dirección IP y bloquea el acceso fuera del área configurada.

## Características

**Tutorías**

- Búsqueda de tutores por nombre, materia o área de conocimiento.
- Gestión de materias por tutor, agrupadas por área de conocimiento.
- Solicitud de clases con fecha, hora, duración y material adjunto.
- Aceptación o rechazo de solicitudes desde el panel del tutor.
- Historial de sesiones y su estado para tutores y estudiantes.
- Restricción geográfica automática mediante detección de IP.

**Simulacros de examen**

- Generación de simulacros diagnósticos (antes de la clase) y de refuerzo (después de la clase), basados en el material de la sesión.
- Generación de preguntas a través de un microservicio de inteligencia artificial independiente del sistema principal.
- Flujo de revisión: el tutor puede editar, aprobar o rechazar el contenido generado antes de publicarlo al estudiante.
- Seguimiento de estado por simulacro (borrador, pendiente de auditoría, aprobado, cerrado, entre otros).

**Pagos**

- Registro simulado de cobro por sesión (no se procesan pagos reales ni se almacenan datos completos de tarjeta).
- Cálculo automático del porcentaje correspondiente al tutor.
- Liberación manual de fondos por parte de un administrador, con auditoría de fecha y responsable.
- Notificación por correo del estado del pago.

**Plataforma**

- Panel de administración diferenciado para tutores, estudiantes y administradores.
- Interfaz responsiva con Bootstrap 5.
- Envío de notificaciones y correos transaccionales (confirmación, cancelación, acreditación de pagos).
- Almacenamiento de archivos estáticos y multimedia listo para producción (WhiteNoise y almacenamiento compatible con S3).

## Tecnologías

<table>
  <tr><th>Capa</th><th>Tecnología</th><th>Propósito</th></tr>
  <tr>
    <td>Backend</td>
    <td><img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python"> <img src="https://img.shields.io/badge/Django-5.2.8-092E20?logo=django&logoColor=white" alt="Django"></td>
    <td>Lógica de negocio, vistas y panel de administración</td>
  </tr>
  <tr>
    <td>Microservicio de IA</td>
    <td><img src="https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white" alt="FastAPI"> <img src="https://img.shields.io/badge/httpx-async-000000?logo=python&logoColor=white" alt="httpx"></td>
    <td>Generación asíncrona de simulacros mediante proveedores externos de IA (DeepSeek, Grok)</td>
  </tr>
  <tr>
    <td>Base de datos</td>
<<<<<<< HEAD
    <td><img src="https://img.shields.io/badge/PostgreSQL-Supabase-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL"></td>
    <td>Persistencia de datos, alojada en Supabase y gestionada con <code>dj-database-url</code></td>
=======
    <td><img src="https://img.shields.io/badge/PostgreSQL-Producción-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL"> <img src="https://img.shields.io/badge/SQLite-Desarrollo-003B57?logo=sqlite&logoColor=white" alt="SQLite"></td>
    <td>Persistencia de datos, gestionada con <code>dj-database-url</code></td>
>>>>>>> 4380e8862c08052d6f77557f7c80ad7659926d3c
  </tr>
  <tr>
    <td>Despliegue</td>
    <td><img src="https://img.shields.io/badge/Railway-Nixpacks-0B0D0E?logo=railway&logoColor=white" alt="Railway"></td>
    <td>Hosting y despliegue continuo</td>
  </tr>
  <tr>
    <td>Frontend</td>
    <td><img src="https://img.shields.io/badge/Bootstrap-5-7952B3?logo=bootstrap&logoColor=white" alt="Bootstrap"> <img src="https://img.shields.io/badge/Django%20Templates-092E20?logo=django&logoColor=white" alt="Django Templates"></td>
    <td>Interfaz web responsiva</td>
  </tr>
  <tr>
    <td>Archivos estáticos</td>
    <td><img src="https://img.shields.io/badge/WhiteNoise-black" alt="WhiteNoise"></td>
    <td>Servido de CSS y JS en producción</td>
  </tr>
  <tr>
    <td>Almacenamiento de medios</td>
    <td><img src="https://img.shields.io/badge/Supabase-S3%20compatible-3FCF8E?logo=supabase&logoColor=white" alt="Supabase"></td>
    <td>Archivos subidos por usuarios (django-storages)</td>
  </tr>
  <tr>
    <td>Geolocalización</td>
    <td><img src="https://img.shields.io/badge/ipgeolocation.io-API-blue" alt="ipgeolocation.io"></td>
    <td>Detección de país por dirección IP</td>
  </tr>
  <tr>
    <td>Correo</td>
    <td><img src="https://img.shields.io/badge/Resend-django--anymail-000000?logo=resend&logoColor=white" alt="Resend"></td>
    <td>Envío de notificaciones transaccionales</td>
  </tr>
  <tr>
    <td>Videoconferencia</td>
<<<<<<< HEAD
    <td><img src="https://img.shields.io/badge/Google%20Meet-external-4285F4?logo=googlemeet&logoColor=white" alt="Google Meet"></td>
    <td>Enlace de Google Meet generado por el tutor, validado por dominio (<code>meet.google.com</code>)</td>
=======
    <td><img src="https://img.shields.io/badge/Google%20Meet%20%2F%20Zoom-external-4285F4?logo=googlemeet&logoColor=white" alt="Google Meet / Zoom"></td>
    <td>Enlace externo generado por el tutor</td>
>>>>>>> 4380e8862c08052d6f77557f7c80ad7659926d3c
  </tr>
</table>

## Requisitos

Antes de instalar el proyecto, verifica que cuentas con lo siguiente:

- Python 3.12 o superior
- pip (gestor de paquetes de Python)
- Git
<<<<<<< HEAD
- Acceso a una base de datos PostgreSQL (el proyecto usa Supabase tanto en desarrollo como en producción; no requiere PostGIS ni GDAL)
=======
- Una base de datos PostgreSQL (opcional en desarrollo; SQLite se usa por defecto cuando `DEBUG=True`)
>>>>>>> 4380e8862c08052d6f77557f7c80ad7659926d3c
- Una clave de API de [ipgeolocation.io](https://ipgeolocation.io/) si se desea probar la restricción geográfica
- Node.js **no** es necesario; el frontend se sirve directamente desde las plantillas de Django

## Instalación

<details open>
<summary><strong>Paso a paso</strong></summary>

**1. Clonar el repositorio**

```bash
git clone https://github.com/levi1519/subjectSupport.git
cd subjectSupport
git checkout front-apruebaya
```

**2. Crear y activar un entorno virtual**

```bash
python -m venv env

# Windows
env\Scripts\activate

# macOS / Linux
source env/bin/activate
```

**3. Instalar dependencias**

```bash
pip install -r requirements.txt
```

**4. Configurar variables de entorno**

Crea un archivo `.env` en la raíz del proyecto con, al menos, las siguientes variables:

```env
DEBUG=True
SECRET_KEY=clave-secreta-de-al-menos-50-caracteres
ALLOWED_HOSTS=localhost,127.0.0.1
SKIP_GEO_CHECK=True
<<<<<<< HEAD
DATABASE_URL=postgresql://usuario:password@host:5432/nombre_bd
=======
>>>>>>> 4380e8862c08052d6f77557f7c80ad7659926d3c
```

Consulta la tabla completa de [variables de entorno](#variables-de-entorno) para producción y funcionalidades opcionales (correo, IA, almacenamiento).

**5. Aplicar migraciones**

```bash
python manage.py migrate
```

**6. Crear un superusuario**

```bash
python manage.py createsuperuser
```

**7. Iniciar el servidor de desarrollo**

```bash
python manage.py runserver
```

La aplicación queda disponible en `http://127.0.0.1:8000/`.

</details>

<<<<<<< HEAD
> **Nota:** en desarrollo local no es necesario instalar GDAL ni PostGIS; el proyecto se conecta a PostgreSQL (Supabase) tanto en desarrollo como en producción a través de `DATABASE_URL`.
=======
> **Nota:** en desarrollo local no es necesario instalar GDAL ni PostGIS; el proyecto usa SQLite por defecto cuando `DEBUG=True`.
>>>>>>> 4380e8862c08052d6f77557f7c80ad7659926d3c

### Variables de entorno

| Variable | Descripción | Requerida |
|---|---|---|
| `SECRET_KEY` | Clave secreta de Django | Sí |
| `DEBUG` | Activa el modo desarrollo | Sí |
| `ALLOWED_HOSTS` | Hosts permitidos, separados por coma | Sí en producción |
<<<<<<< HEAD
| `DATABASE_URL` | Cadena de conexión a PostgreSQL (Supabase) | Sí |
=======
| `DATABASE_URL` | Cadena de conexión a PostgreSQL | Sí en producción |
>>>>>>> 4380e8862c08052d6f77557f7c80ad7659926d3c
| `CSRF_TRUSTED_ORIGINS` | Orígenes de confianza para CSRF | Sí en producción |
| `SKIP_GEO_CHECK` | Omite la verificación geográfica (solo desarrollo) | No |
| `IPGEOLOCATION_API_KEY` | Clave de API para geolocalización por IP | No |
| `AI_PROXY_INTERNAL_URL` | URL interna del microservicio `ai_proxy` | No |
| `AI_PROXY_PUBLIC_URL` | URL pública del microservicio `ai_proxy`, usada por el navegador | No |
| `INTERNAL_API_SECRET` | Secreto compartido entre Django y `ai_proxy` | No |
| `DJANGO_PUBLIC_URL` | URL pública de Django, usada por `ai_proxy` para callbacks | No |
<<<<<<< HEAD
| `DEEPSEEK_API_KEY` | Clave de API del proveedor de IA (DeepSeek) usado en simulacros | No |
| `GROK_API_KEY` | Clave de API del proveedor de IA (Grok) usado en simulacros | No |
=======
| `DEEPSEEK_API_KEY` | Clave de API del proveedor de IA usado en simulacros | No |
>>>>>>> 4380e8862c08052d6f77557f7c80ad7659926d3c
| `ANYMAIL_RESEND_API_KEY` | Clave de API de Resend para correo transaccional | No |
| `SUPABASE_S3_KEY_ID` / `SUPABASE_S3_SECRET` / `SUPABASE_S3_BUCKET` / `SUPABASE_S3_URL` | Credenciales de almacenamiento S3 compatible (Supabase) | No |

### Despliegue en Railway

1. Conectar el repositorio de GitHub al proyecto de Railway.
2. Configurar las variables de entorno en el panel de Railway.
3. Railway detecta automáticamente la configuración mediante `nixpacks.toml`.
4. Las migraciones se ejecutan en cada despliegue a través de `build.sh`.
5. El servidor se inicia con Gunicorn definido en `start.sh`.

El microservicio `ai_proxy` (FastAPI) se despliega de forma independiente; su configuración de Railway se encuentra en `ai_proxy/railway.toml`.

## Uso

Puedes explorar la plataforma ya desplegada en [subjectsupport-latammvp-production.up.railway.app](https://subjectsupport-latammvp-production.up.railway.app/) sin necesidad de instalarla localmente.

Una vez levantado el servidor de desarrollo, los principales puntos de entrada son:

| Ruta | Descripción |
|---|---|
| `/` | Enrutador según ubicación geográfica del visitante |
| `/tutores/` | Registro e ingreso de tutores |
| `/estudiantes/` | Registro e ingreso de estudiantes |
| `/accounts/` | Gestión de perfil de usuario autenticado |
| `/simulators/` | Simulacros de examen asociados a una sesión |
| `/payments/` | Módulo de pagos por sesión |
| `/gestion-ay-2026-4/` | Panel de administración de Django |

**Rol tutor:** gestiona sus materias y tarifa, revisa solicitudes de clase en su panel, comparte el enlace de videoconferencia y, tras la sesión, puede generar y aprobar simulacros de examen para el estudiante.

**Rol estudiante:** busca tutores, solicita clases adjuntando material de estudio, revisa el estado de sus sesiones y resuelve los simulacros publicados por su tutor.

**Rol administrador:** gestiona usuarios, materias, áreas de conocimiento, países habilitados y la liberación de pagos a tutores desde el panel de Django.

## Estructura del proyecto

```
subjectSupport/
├── ai_proxy/                  Microservicio FastAPI para generación de simulacros por IA
├── apps/
│   ├── accounts/              Usuarios, tutores, estudiantes y materias
│   ├── academicTutoring/      Sesiones de clase, disponibilidad y configuración de plataforma
│   ├── simulators/            Simulacros de examen y su flujo de revisión
│   └── payments/              Registro y liberación de pagos por sesión
├── geoconfig/                 Middleware y lógica de restricción geográfica
├── subjectSupport/            Configuración principal de Django (settings, urls)
├── templates/                 Plantillas HTML base, dashboards y correos
├── static/                    CSS y recursos estáticos globales
├── tests_functional/          Suite de pruebas funcionales end-to-end
├── manage.py
├── requirements.txt
└── nixpacks.toml / build.sh / start.sh   Configuración de despliegue en Railway
```

## Pruebas

El proyecto organiza sus pruebas en tres niveles:

- **Pruebas unitarias**, dentro de cada aplicación (`apps/accounts/tests.py`, `apps/academicTutoring/tests.py`, `apps/payments/tests.py`), enfocadas en modelos y managers.
- **Pruebas de integración**, que verifican la interacción entre vistas, formularios y la base de datos dentro de cada app.
- **Pruebas funcionales**, en el directorio `tests_functional/`, que simulan flujos completos de usuario (registro, autenticación, sesiones, simulacros y panel de administración).

Para ejecutar las pruebas por aplicación:

```bash
python manage.py test apps.accounts
python manage.py test apps.academicTutoring
python manage.py test apps.payments
```

Para ejecutar la suite funcional completa:

```bash
python tests_functional/run_all.py
```

## Contribución

Este repositorio corresponde a un trabajo de titulación individual, por lo que no se aceptan contribuciones externas de forma pública. Si formas parte del equipo de desarrollo del proyecto:

1. Crea una rama a partir de `front-apruebaya` con un nombre descriptivo (`feature/nombre-corto` o `fix/nombre-corto`).
2. Realiza cambios acotados: un archivo o módulo por corrección cuando sea posible.
3. Verifica el estado antes de modificar con `git status` y revisa los cambios con `git diff` antes de confirmar.
4. Usa mensajes de commit en formato `tipo: descripción corta` (por ejemplo, `fix: error en búsqueda de tutores` o `feat: campo material_url en solicitud`).
5. Abre un pull request describiendo el cambio y, si aplica, las pruebas ejecutadas.

## Licencia

<<<<<<< HEAD
Este proyecto se desarrolla con fines académicos como parte de un trabajo de titulación (estudio de caso) y no cuenta, al momento, con un archivo de licencia formal en el repositorio. Todos los derechos sobre el código quedan reservados a su autor salvo que se indique lo contrario. Si el proyecto será publicado o reutilizado fuera del ámbito académico, se recomienda añadir un archivo `LICENSE` explícito (por ejemplo, MIT o Apache 2.0) antes de su distribución.
=======
Este proyecto se desarrolla con fines académicos como parte de un trabajo de titulación (estudio de caso) y no cuenta, al momento, con un archivo de licencia formal en el repositorio. Todos los derechos sobre el código quedan reservados a su autor salvo que se indique lo contrario. Si el proyecto será publicado o reutilizado fuera del ámbito académico, se recomienda añadir un archivo `LICENSE` explícito (por ejemplo, MIT o Apache 2.0) antes de su distribución.
>>>>>>> 4380e8862c08052d6f77557f7c80ad7659926d3c
