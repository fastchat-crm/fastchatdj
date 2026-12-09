import json
import os
import subprocess
import sys

from django.test import SimpleTestCase

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VALIDADOR = os.path.join(REPO, 'scripts', 'validar_estructura.py')
GUARDIA = os.path.join(REPO, 'scripts', 'guardia_ia.py')


def correr(script, *args, entrada=''):
    return subprocess.run([sys.executable, script, *args], input=entrada, capture_output=True, text=True,
                          encoding='utf-8', errors='replace', cwd=REPO)


def decision(herramienta, **entrada):
    salida = correr(GUARDIA, entrada=json.dumps({'tool_name': herramienta, 'tool_input': entrada})).stdout
    if not salida.strip():
        return None
    return json.loads(salida)['hookSpecificOutput']['permissionDecision']


class EstructuraDelRepoTests(SimpleTestCase):

    def test_el_repo_no_tiene_violaciones_nuevas(self):
        resultado = correr(VALIDADOR)
        self.assertEqual(resultado.returncode, 0, resultado.stdout + resultado.stderr)


class GuardiaTests(SimpleTestCase):

    def test_niega_los_secretos(self):
        self.assertEqual(decision('Read', file_path=os.path.join(REPO, 'credenciales.json')), 'deny')
        self.assertEqual(decision('Bash', command='cat credenciales.json'), 'deny')
        self.assertIsNone(decision('Read', file_path=os.path.join(REPO, 'credenciales_template.json')))

    def test_niega_git_destructivo_y_manage(self):
        for comando in ('git push --force origin master', 'git reset --hard HEAD~1', 'git commit --no-verify -m "x"',
                        'python manage.py runserver', 'python manage.py migrate', 'python manage.py makemigrations',
                        'git add -f seguridad/migrations/0001_initial.py', 'git config core.hooksPath /dev/null'):
            self.assertEqual(decision('Bash', command=comando), 'deny', comando)

    def test_deja_pasar_lo_permitido(self):
        for comando in ('git status', 'git add core/funciones.py', 'python scripts/validar_estructura.py'):
            self.assertIsNone(decision('Bash', command=comando), comando)
        self.assertIsNone(decision('Edit', file_path=os.path.join(REPO, 'core', 'funciones.py')))

    def test_las_guardias_las_aprueba_una_persona(self):
        self.assertEqual(decision('Edit', file_path=os.path.join(REPO, 'scripts', 'estructura_base.json')), 'ask')
        self.assertEqual(decision('Bash', command='python scripts/validar_estructura.py --actualizar-base'), 'ask')
