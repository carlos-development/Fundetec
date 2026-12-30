"""Contrato del corte en línea. Ejecutable durante la captura y la restauración aislada."""
import json
import re
import subprocess

from reader import require

REFERENCES = """
SELECT coalesce(json_agg(array[path, hash, size::text] ORDER BY path), '[]') FROM (
 SELECT archivo AS path, sha256 AS hash, tamano_bytes AS size
 FROM financiacion_educativa_documentofinanciacion
 UNION ALL SELECT archivo, hash_sha256, tamano_bytes
 FROM financiacion_educativa_artefactocontractualeducativo
 UNION ALL SELECT archivo_firmado, hash_firmado_sha256, tamano_firmado_bytes
 FROM financiacion_educativa_artefactocontractualeducativo WHERE coalesce(archivo_firmado,'') <> ''
 UNION ALL SELECT archivo, sha256, tamano_bytes FROM financiacion_educativa_archivorecaudoeducativo
) AS objects
"""
CONTROLS = """
SELECT json_build_object(
 'schema',(SELECT json_agg(app || '.' || name ORDER BY app,name) FROM django_migrations),
 'constraints',(SELECT json_agg(json_build_array(conrelid::regclass::text, conname, convalidated,
                   pg_get_constraintdef(oid)) ORDER BY conrelid::regclass::text, conname)
                FROM pg_constraint WHERE connamespace='public'::regnamespace),
 'triggers',(SELECT json_agg(pg_get_triggerdef(t.oid) ORDER BY pg_get_triggerdef(t.oid))
             FROM pg_trigger t JOIN pg_class c ON t.tgrelid=c.oid
             WHERE c.relnamespace='public'::regnamespace AND NOT t.tgisinternal AND t.tgenabled='O'),
 'bank',(SELECT json_build_array(count(*),sum(monto_recibido)::text)
         FROM financiacion_educativa_conciliacionrecaudoeducativo),
 'applied',(SELECT json_build_array(count(*),sum(capital_aplicado)::text,sum(interes_aplicado)::text)
            FROM financiacion_educativa_aplicacioncuotaeducativa),
 'ledger',(SELECT json_agg(amounts ORDER BY tipo) FROM (
     SELECT tipo, json_build_array(tipo,count(*),sum(importe)::text,sum(capital)::text,
                   sum(intereses)::text,sum(sin_destino)::text) amounts
     FROM financiacion_educativa_movimientolibroeducativo GROUP BY tipo) net)
)
"""
SEQUENCES = """
SELECT coalesce(json_agg(json_build_array(s.relname, t.relname, a.attname,
 seqincrement, seqcycle, seqmax) ORDER BY s.relname),'[]')
FROM pg_class s JOIN pg_sequence q ON s.oid=q.seqrelid
LEFT JOIN pg_depend d ON d.objid=s.oid AND d.classid='pg_class'::regclass
 AND d.refclassid='pg_class'::regclass AND d.deptype IN ('a','i')
LEFT JOIN pg_class t ON t.oid=d.refobjid
LEFT JOIN pg_attribute a ON a.attrelid=t.oid AND a.attnum=d.refobjsubid
WHERE s.relnamespace='public'::regnamespace
"""


class Session:
    """Un único psql conserva la transacción. Nunca propagar stderr ni valores de las filas."""

    def __init__(self, pg):
        self.pg = pg

    def __enter__(self):
        self.child = subprocess.Popen(
            ['psql', '-XqAtw', '-v', 'ON_ERROR_STOP=1'], env=self.pg,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding='utf-8')
        self.child.stdin.write(
            "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET LOCAL timezone='UTC';"
            "SET LOCAL search_path=pg_catalog,public; SET LOCAL lock_timeout='4s';"
            "SET LOCAL idle_in_transaction_session_timeout='150s';\n")
        return self

    def __call__(self, sql):
        self.child.stdin.write("SELECT to_jsonb(value)::text FROM (" + sql + ') rowdata(value);\n')
        self.child.stdin.flush()
        result = self.child.stdout.readline()
        require(result.endswith('\n'), 'Exportador no disponible')
        return json.loads(result)

    def __exit__(self, *exc):
        self.child.stdin.close()  # EOF revierte la transacción de lectura
        self.child.stdout.close()
        try:
            code = self.child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.child.kill()
            self.child.wait()
            raise
        if not exc[0]:
            require(code == 0, 'Sesión interrumpida')


def documents(query):
    rows = query(REFERENCES)
    refs = {}
    for key, digest, size in rows:
        require(key and digest and re.fullmatch('[a-f0-9]{64}', digest)
                and size and int(size) > 0, 'Falta referencia local, tamaño o huella')
        item = [digest, int(size)]
        require(refs.setdefault(key, item) == item, 'Versiones incompatibles')
    return refs


def controls(query):
    info = query(CONTROLS)
    names = query("""SELECT json_agg(relname ORDER BY relname) FROM pg_class
                     WHERE relnamespace='public'::regnamespace AND relkind='r'""")
    for table in names:
        require(re.fullmatch('[a-z0-9_]+', table), 'Tabla inesperada')
    # Resúmenes independientes de OID, orden físico y propietarios de restauración.
    parts = [f"""SELECT '{name}' AS k,json_build_array(count(*),encode(sha256(convert_to(
                coalesce(string_agg(h,',' ORDER BY h COLLATE "C"),''),'UTF8')),'hex')) v
                FROM (SELECT encode(sha256(convert_to(to_jsonb(t)::text,'UTF8')),'hex') h
                FROM public."{name}" t) items""" for name in names]
    info['tables'] = query("SELECT json_object_agg(k,v) FROM (" + " UNION ALL ".join(parts) + ") a")
    info['sequences'] = query(SEQUENCES)
    return info


def validate_sequences(query, sequences):
    # El last_value de pg_dump puede haber avanzado desde el corte. No rebobinarlo.
    parts = []
    for seq, table, col, step, cycle, limit in sequences:
        require(all(x and re.fullmatch('[a-z0-9_]+', x) for x in (seq, table, col))
                and step == 1 and not cycle, 'Secuencia sin contrato de recuperación')
        parts.append(f"""SELECT n <= {limit} AND NOT EXISTS
            (SELECT FROM public."{table}" WHERE "{col}" >= n) AS ok
            FROM (SELECT last_value::numeric+is_called::int n FROM public."{seq}") a""")
    require(parts and query('SELECT bool_and(ok)::int FROM (' + ' UNION ALL '.join(parts) + ') b') == 1,
            'Secuencia agotada o con riesgo de colisión')


def canonical(checks):
    # PG16 puede volver a analizar un cast varchar[] -> text[] aplicando
    # el mismo cast a cada literal. Normalizar sólo ese caso, sin quitar paréntesis.
    literal = r"'[A-Z_0-9]+'::character varying"
    array = rf"\(ARRAY\[({literal}(?:, {literal})*)\]\)::text\[\]"

    def expand(match):
        return 'ARRAY[' + ', '.join('(' + item + ')::text' for item in match[1].split(', ')) + ']'

    return dict(checks, constraints=[
        [table, name, valid, re.sub(array, expand, definition)]
        for table, name, valid, definition in checks['constraints']
    ])


def verify_database(pg, metadata):
    with Session(pg) as query:
        require(documents(query) == metadata['objects'], 'Referencias distintas')
        checks = controls(query)
        require(canonical(checks) == canonical(metadata['controls']), 'Corte restaurado distinto')
        validate_sequences(query, checks['sequences'])
