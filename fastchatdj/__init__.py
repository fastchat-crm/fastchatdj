import os

# langchain_core importa `transformers` al cargar cualquier proveedor de IA, y
# transformers, con USE_TORCH en AUTO, importa torch (~450 MB y ~2,5 s de CPU por
# proceso). Ningún código de fastchat usa torch a través de transformers: solo
# whisper lo necesita, y lo importa él mismo al transcribir. Este paquete se importa
# antes que los ajustes en gunicorn, Daphne, los crons y manage.py, así que vale
# para todos. Con setdefault, una variable puesta en el entorno sigue mandando.
os.environ.setdefault('USE_TORCH', '0')
os.environ.setdefault('TRANSFORMERS_VERBOSITY', 'error')
