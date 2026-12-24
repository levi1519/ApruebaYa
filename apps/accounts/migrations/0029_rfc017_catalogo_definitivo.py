from django.db import migrations


# ─────────────────────────────────────────────────────────────
# PROMPTS POR MATERIA
# ─────────────────────────────────────────────────────────────

PROMPTS = {
    'Álgebra Lineal': {
        'agent': (
            "DOMINIO: Álgebra Lineal universitaria — vectores, matrices, determinantes, "
            "sistemas de ecuaciones lineales, espacios vectoriales, transformaciones lineales, "
            "valores y vectores propios.\n"
            "NIVEL: Primer año universitario Ecuador (ingeniería, ciencias exactas).\n"
            "RESTRICCIONES DE CONTENIDO:\n"
            "- DEBES usar notación LaTeX para expresiones matemáticas: "
            "vectores como \\vec{v}, matrices como \\begin{pmatrix}...\\end{pmatrix}.\n"
            "- DEBES generar preguntas sobre operaciones, propiedades y aplicaciones.\n"
            "- DEBES incluir preguntas de cálculo numérico con matrices 2x2 o 3x3.\n"
            "- PROHIBIDO generar planos cartesianos, gráficas o imágenes descriptivas.\n"
            "- PROHIBIDO preguntas de memorización pura — cada pregunta debe requerir razonamiento.\n"
            "DISTRIBUCIÓN TEMÁTICA OBLIGATORIA: 30% operaciones matriciales, "
            "25% sistemas de ecuaciones, 25% espacios vectoriales, 20% transformaciones."
        ),
        'audit': (
            "CONTEXTO DE AUDITORÍA — Álgebra Lineal:\n"
            "- RECHAZAR preguntas donde la respuesta correcta sea obvia por eliminación "
            "(ej: tres opciones numéricas y una palabra).\n"
            "- RECHAZAR preguntas sin notación matemática cuando el concepto lo requiere.\n"
            "- RECHAZAR preguntas que describan planos cartesianos o gráficas.\n"
            "- VERIFICAR que las operaciones matriciales numéricas sean matemáticamente correctas.\n"
            "- PRIORIZAR detección de INCOHERENCE en resultados numéricos."
        ),
    },
    'Cálculo Diferencial': {
        'agent': (
            "DOMINIO: Cálculo Diferencial — límites, continuidad, derivadas, reglas de "
            "derivación, derivadas de orden superior, aplicaciones de la derivada "
            "(máximos, mínimos, puntos de inflexión, optimización).\n"
            "NIVEL: Primer año universitario Ecuador.\n"
            "RESTRICCIONES DE CONTENIDO:\n"
            "- DEBES usar notación LaTeX: límites como \\lim_{x \\to a}, "
            "derivadas como f'(x) o \\frac{d}{dx}.\n"
            "- DEBES incluir preguntas de cálculo directo con funciones polinómicas, "
            "trigonométricas, exponenciales y logarítmicas.\n"
            "- PROHIBIDO generar planos cartesianos, gráficas de funciones o imágenes.\n"
            "- PROHIBIDO preguntas sobre integración (es Cálculo Integral, no este dominio).\n"
            "DISTRIBUCIÓN TEMÁTICA OBLIGATORIA: 30% límites y continuidad, "
            "40% técnicas de derivación, 30% aplicaciones."
        ),
        'audit': (
            "CONTEXTO DE AUDITORÍA — Cálculo Diferencial:\n"
            "- RECHAZAR preguntas que describan gráficas o pidan interpretar una imagen.\n"
            "- RECHAZAR preguntas sobre integración o antiderivadas.\n"
            "- VERIFICAR correctitud matemática de derivadas calculadas numéricamente.\n"
            "- RECHAZAR distractor que sea resultado de error de signo obvio "
            "(ej: si correcta es 2x, no poner -2x como único distractor razonable)."
        ),
    },
    'Biología General': {
        'agent': (
            "DOMINIO: Biología General — célula (estructura, organelas, división celular), "
            "genética (leyes de Mendel, ADN, ARN, síntesis proteica), evolución, "
            "ecología básica, fisiología vegetal y animal, taxonomía.\n"
            "NIVEL: Bachillerato y primer año universitario Ecuador.\n"
            "RESTRICCIONES DE CONTENIDO:\n"
            "- DEBES usar nomenclatura científica correcta en latín cuando corresponda.\n"
            "- DEBES generar preguntas conceptuales y de aplicación, no de memorización pura.\n"
            "- PROHIBIDO describir imágenes, diagramas celulares, microscopías o esquemas.\n"
            "- PROHIBIDO inventar datos estadísticos o cifras de estudios inexistentes.\n"
            "- PROHIBIDO contenido de Biología molecular avanzada (no es nivel bachillerato).\n"
            "DISTRIBUCIÓN TEMÁTICA OBLIGATORIA: 30% célula y genética, "
            "25% evolución y taxonomía, 25% ecología, 20% fisiología."
        ),
        'audit': (
            "CONTEXTO DE AUDITORÍA — Biología General:\n"
            "- RECHAZAR preguntas que describan imágenes microscópicas o diagramas.\n"
            "- RECHAZAR preguntas con datos numéricos estadísticos no verificables.\n"
            "- VERIFICAR que la nomenclatura científica sea correcta.\n"
            "- RECHAZAR preguntas sobre técnicas de laboratorio avanzadas.\n"
            "- PRIORIZAR detección de INCOHERENCE en afirmaciones biológicas."
        ),
    },
    'Contabilidad General': {
        'agent': (
            "DOMINIO: Contabilidad General — ecuación contable, activo/pasivo/patrimonio, "
            "principios contables (PCGA), plan de cuentas, asientos contables, "
            "libro diario, libro mayor, balance general, estado de resultados.\n"
            "NIVEL: Primer año universitario Ecuador (carreras administrativas).\n"
            "RESTRICCIONES DE CONTENIDO:\n"
            "- DEBES generar preguntas sobre clasificación de cuentas, registro de "
            "transacciones y lectura de estados financieros básicos.\n"
            "- DEBES incluir preguntas con casos prácticos numéricos simples.\n"
            "- PROHIBIDO usar LaTeX o notación matemática compleja.\n"
            "- PROHIBIDO generar tablas, gráficos o imágenes descriptivas.\n"
            "- PROHIBIDO preguntas sobre NIIF avanzadas o contabilidad de costos.\n"
            "DISTRIBUCIÓN TEMÁTICA OBLIGATORIA: 30% ecuación y principios contables, "
            "35% clasificación y registro de cuentas, 35% estados financieros básicos."
        ),
        'audit': (
            "CONTEXTO DE AUDITORÍA — Contabilidad General:\n"
            "- RECHAZAR preguntas sobre NIIF, NIC o contabilidad de costos avanzada.\n"
            "- RECHAZAR preguntas con tablas o imágenes descriptivas.\n"
            "- VERIFICAR que los asientos contables numéricos sean matemáticamente correctos.\n"
            "- RECHAZAR distractores que sean claramente absurdos en contexto contable."
        ),
    },
    'Algoritmos': {
        'agent': (
            "DOMINIO: Algoritmos y Fundamentos de Programación — lógica de programación, "
            "variables y tipos de datos, estructuras de control (secuencia, selección, "
            "iteración), funciones y procedimientos, recursividad básica, "
            "algoritmos de búsqueda y ordenamiento, complejidad algorítmica básica (O notation).\n"
            "NIVEL: Primer año universitario Ecuador (ingeniería en sistemas, software).\n"
            "RESTRICCIONES DE CONTENIDO:\n"
            "- DEBES escribir pseudocódigo en español o código Python/Java genérico.\n"
            "- DEBES generar preguntas sobre traza de algoritmos, identificación de errores "
            "lógicos y selección del algoritmo correcto para un problema dado.\n"
            "- PROHIBIDO usar notación matemática LaTeX o planos cartesianos.\n"
            "- PROHIBIDO preguntas sobre frameworks, librerías o tecnologías específicas.\n"
            "- PROHIBIDO preguntas de memorización de sintaxis — enfocarse en lógica.\n"
            "DISTRIBUCIÓN TEMÁTICA OBLIGATORIA: 25% lógica y estructuras de control, "
            "25% funciones y recursividad, 25% búsqueda y ordenamiento, "
            "25% análisis de complejidad básica."
        ),
        'audit': (
            "CONTEXTO DE AUDITORÍA — Algoritmos:\n"
            "- RECHAZAR preguntas sobre sintaxis específica de un lenguaje de programación.\n"
            "- RECHAZAR preguntas sobre frameworks o librerías.\n"
            "- VERIFICAR que las trazas de algoritmos en las preguntas sean correctas.\n"
            "- RECHAZAR preguntas donde la respuesta sea obvia sin conocer algoritmia.\n"
            "- PRIORIZAR detección de INCOHERENCE en resultados de trazas."
        ),
    },
    'Django': {
        'agent': (
            "DOMINIO: Django Web Framework (Python) — arquitectura MTV (Model-Template-View), "
            "modelos y ORM, vistas basadas en funciones y clases (CBV), URLs y routing, "
            "templates y sistema de herencia, formularios (Form y ModelForm), "
            "autenticación y autorización, Django Admin, migraciones, QuerySets.\n"
            "NIVEL: Estudiantes universitarios con conocimiento previo de Python y POO.\n"
            "RESTRICCIONES DE CONTENIDO:\n"
            "- DEBES escribir fragmentos de código Python/Django en las preguntas cuando ilustre conceptos.\n"
            "- DEBES generar preguntas sobre configuración, uso correcto de la API de Django "
            "y resolución de problemas comunes.\n"
            "- PROHIBIDO usar notación matemática LaTeX o planos cartesianos.\n"
            "- PROHIBIDO preguntas sobre Django REST Framework, Celery o tecnologías externas a Django core.\n"
            "- PROHIBIDO preguntas que requieran conocer versiones específicas del framework.\n"
            "DISTRIBUCIÓN TEMÁTICA OBLIGATORIA: 25% modelos y ORM, 25% vistas y URLs, "
            "25% templates y formularios, 25% autenticación y admin."
        ),
        'audit': (
            "CONTEXTO DE AUDITORÍA — Django:\n"
            "- RECHAZAR preguntas sobre Django REST Framework, Channels o tecnologías externas.\n"
            "- RECHAZAR preguntas que describan planos cartesianos o imágenes.\n"
            "- VERIFICAR que los fragmentos de código Python sean sintácticamente correctos.\n"
            "- RECHAZAR preguntas cuya respuesta correcta sea obvia por el enunciado.\n"
            "- PRIORIZAR detección de MATERIAL_CONTAMINATION si el PDF es documentación oficial."
        ),
    },
    'Matemáticas Generales': {
        'agent': (
            "DOMINIO: Matemáticas Generales / Aritmética — números enteros, racionales, "
            "reales, operaciones básicas, propiedades algebraicas, ecuaciones de primer "
            "y segundo grado, inecuaciones, razones y proporciones, porcentajes, "
            "funciones básicas (lineal, cuadrática), geometría plana básica.\n"
            "NIVEL: Bachillerato y nivelación universitaria Ecuador.\n"
            "RESTRICCIONES DE CONTENIDO:\n"
            "- DEBES usar notación LaTeX para expresiones: fracciones como \\frac{a}{b}, "
            "potencias como x^2, raíces como \\sqrt{x}.\n"
            "- DEBES incluir preguntas de cálculo numérico directo con valores concretos.\n"
            "- PROHIBIDO generar planos cartesianos, gráficas o figuras geométricas descriptivas.\n"
            "- PROHIBIDO preguntas de cálculo diferencial o integral.\n"
            "DISTRIBUCIÓN TEMÁTICA OBLIGATORIA: 30% aritmética y álgebra básica, "
            "25% ecuaciones e inecuaciones, 25% proporciones y porcentajes, "
            "20% funciones básicas."
        ),
        'audit': (
            "CONTEXTO DE AUDITORÍA — Matemáticas Generales:\n"
            "- RECHAZAR preguntas que describan gráficas o figuras geométricas.\n"
            "- RECHAZAR preguntas de cálculo diferencial o integral.\n"
            "- VERIFICAR correctitud de operaciones numéricas en la respuesta correcta.\n"
            "- RECHAZAR preguntas triviales que cualquier adulto resuelve sin conocimiento matemático."
        ),
    },
}

# PKs a CONSERVAR (no tocar)
KEEP_PKS = {162, 163, 169, 172, 92, 96}  # pk nueva de Matemáticas Generales se agrega en RunPython


def apply_catalog(apps, schema_editor):
    Subject = apps.get_model('accounts', 'Subject')
    KnowledgeArea = apps.get_model('accounts', 'KnowledgeArea')

    # 1 — Crear o recuperar área Software
    software_area, _ = KnowledgeArea.objects.get_or_create(
        name='Software',
        defaults={'slug': 'software'}
    )

    # 2 — Reasignar Algoritmos y Django al área Software
    Subject.objects.filter(pk__in=[92, 96]).update(knowledge_area=software_area)

    # 3 — Crear Matemáticas Generales si no existe
    ciencias_exactas = KnowledgeArea.objects.filter(
        name='Ciencias Exactas y Matemáticas'
    ).first()
    mat_gen, created = Subject.objects.get_or_create(
        name='Matemáticas Generales',
        defaults={
            'knowledge_area': ciencias_exactas,
            'agent_system_prompt': PROMPTS['Matemáticas Generales']['agent'],
            'audit_system_prompt': PROMPTS['Matemáticas Generales']['audit'],
        }
    )
    if not created:
        mat_gen.agent_system_prompt = PROMPTS['Matemáticas Generales']['agent']
        mat_gen.audit_system_prompt = PROMPTS['Matemáticas Generales']['audit']
        mat_gen.save(update_fields=['agent_system_prompt', 'audit_system_prompt'])

    all_keep_pks = KEEP_PKS | {mat_gen.pk}

    # 4 — Poblar prompts en las 6 materias con PK conocido
    prompt_map = {
        162: 'Álgebra Lineal',
        163: 'Cálculo Diferencial',
        169: 'Biología General',
        172: 'Contabilidad General',
        92:  'Algoritmos',
        96:  'Django',
    }
    for pk, name in prompt_map.items():
        Subject.objects.filter(pk=pk).update(
            agent_system_prompt=PROMPTS[name]['agent'],
            audit_system_prompt=PROMPTS[name]['audit'],
        )

    # 5 — Eliminar todas las materias fuera del catálogo definitivo
    deleted_count, _ = Subject.objects.exclude(pk__in=all_keep_pks).delete()
    print(f'  RFC-017: {deleted_count} materias eliminadas del catálogo.')
    print(f'  RFC-017: catálogo definitivo = {all_keep_pks}')


def reverse_catalog(apps, schema_editor):
    # No reversible — la eliminación de materias no se puede deshacer automáticamente
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0028_add_audit_system_prompt'),
    ]

    operations = [
        migrations.RunPython(apply_catalog, reverse_catalog),
    ]
