"""Bandera del país de un teléfono, deducida del prefijo internacional con una tabla local.

La tabla sale de `static/telinput/js/data.js` (intl-tel-input 17.0.19, el mismo que usan los formularios) con los nombres
en español de CLDR. Sin servicios externos ni librerías nuevas. La bandera se pinta con el sprite que ya está en
`static/telinput/` (`iti__flag iti__<iso>`).

Solo se resuelve un número que parece teléfono: 8 a 15 dígitos (E.164), con `+` o `00` opcional. Un PSID de Messenger,
un IGSID de Instagram o un LID de WhatsApp no es teléfono: `pais_de_contacto` solo mira el número de WhatsApp o un
teléfono escrito a mano distinto del identificador de la red. Sin prefijo reconocible devuelve None: nunca inventa.
"""
import re

PROVEEDORES_TELEFONO = ('baileys', 'meta')
MINIMO_DIGITOS = 8
MAXIMO_DIGITOS = 15

PAISES = (
    ('us', '1', 'Estados Unidos', ()),
    ('ca', '1', 'Canadá', ('204', '226', '236', '249', '250', '289', '306', '343', '365', '387', '403', '416', '418', '431', '437', '438', '450', '506', '514', '519', '548', '579', '581', '587', '604', '613', '639', '647', '672', '705', '709', '742', '778', '780', '782', '807', '819', '825', '867', '873', '902', '905')),
    ('do', '1', 'República Dominicana', ('809', '829', '849')),
    ('pr', '1', 'Puerto Rico', ('787', '939')),
    ('jm', '1', 'Jamaica', ('876', '658')),
    ('as', '1', 'Samoa Americana', ('684',)),
    ('ai', '1', 'Anguila', ('264',)),
    ('ag', '1', 'Antigua y Barbuda', ('268',)),
    ('bs', '1', 'Bahamas', ('242',)),
    ('bb', '1', 'Barbados', ('246',)),
    ('bm', '1', 'Bermudas', ('441',)),
    ('vg', '1', 'Islas Vírgenes Británicas', ('284',)),
    ('ky', '1', 'Islas Caimán', ('345',)),
    ('dm', '1', 'Dominica', ('767',)),
    ('gd', '1', 'Granada', ('473',)),
    ('gu', '1', 'Guam', ('671',)),
    ('ms', '1', 'Montserrat', ('664',)),
    ('mp', '1', 'Islas Marianas del Norte', ('670',)),
    ('kn', '1', 'San Cristóbal y Nieves', ('869',)),
    ('lc', '1', 'Santa Lucía', ('758',)),
    ('vc', '1', 'San Vicente y las Granadinas', ('784',)),
    ('sx', '1', 'Sint Maarten', ('721',)),
    ('tt', '1', 'Trinidad y Tobago', ('868',)),
    ('tc', '1', 'Islas Turcas y Caicos', ('649',)),
    ('vi', '1', 'Islas Vírgenes de EE. UU.', ('340',)),
    ('eg', '20', 'Egipto', ()),
    ('ss', '211', 'Sudán del Sur', ()),
    ('ma', '212', 'Marruecos', ()),
    ('eh', '212', 'Sáhara Occidental', ('5288', '5289')),
    ('dz', '213', 'Argelia', ()),
    ('tn', '216', 'Túnez', ()),
    ('ly', '218', 'Libia', ()),
    ('gm', '220', 'Gambia', ()),
    ('sn', '221', 'Senegal', ()),
    ('mr', '222', 'Mauritania', ()),
    ('ml', '223', 'Mali', ()),
    ('gn', '224', 'Guinea', ()),
    ('ci', '225', 'Côte d’Ivoire', ()),
    ('bf', '226', 'Burkina Faso', ()),
    ('ne', '227', 'Níger', ()),
    ('tg', '228', 'Togo', ()),
    ('bj', '229', 'Benín', ()),
    ('mu', '230', 'Mauricio', ()),
    ('lr', '231', 'Liberia', ()),
    ('sl', '232', 'Sierra Leona', ()),
    ('gh', '233', 'Ghana', ()),
    ('ng', '234', 'Nigeria', ()),
    ('td', '235', 'Chad', ()),
    ('cf', '236', 'República Centroafricana', ()),
    ('cm', '237', 'Camerún', ()),
    ('cv', '238', 'Cabo Verde', ()),
    ('st', '239', 'Santo Tomé y Príncipe', ()),
    ('gq', '240', 'Guinea Ecuatorial', ()),
    ('ga', '241', 'Gabón', ()),
    ('cg', '242', 'Congo', ()),
    ('cd', '243', 'República Democrática del Congo', ()),
    ('ao', '244', 'Angola', ()),
    ('gw', '245', 'Guinea-Bisáu', ()),
    ('io', '246', 'Territorio Británico del Océano Índico', ()),
    ('ac', '247', 'Isla de la Ascensión', ()),
    ('sc', '248', 'Seychelles', ()),
    ('sd', '249', 'Sudán', ()),
    ('rw', '250', 'Ruanda', ()),
    ('et', '251', 'Etiopía', ()),
    ('so', '252', 'Somalia', ()),
    ('dj', '253', 'Yibuti', ()),
    ('ke', '254', 'Kenia', ()),
    ('tz', '255', 'Tanzania', ()),
    ('ug', '256', 'Uganda', ()),
    ('bi', '257', 'Burundi', ()),
    ('mz', '258', 'Mozambique', ()),
    ('zm', '260', 'Zambia', ()),
    ('mg', '261', 'Madagascar', ()),
    ('re', '262', 'Reunión', ()),
    ('yt', '262', 'Mayotte', ('269', '639')),
    ('zw', '263', 'Zimbabue', ()),
    ('na', '264', 'Namibia', ()),
    ('mw', '265', 'Malaui', ()),
    ('ls', '266', 'Lesoto', ()),
    ('bw', '267', 'Botsuana', ()),
    ('sz', '268', 'Esuatini', ()),
    ('km', '269', 'Comoras', ()),
    ('za', '27', 'Sudáfrica', ()),
    ('sh', '290', 'Santa Elena', ()),
    ('er', '291', 'Eritrea', ()),
    ('aw', '297', 'Aruba', ()),
    ('fo', '298', 'Islas Feroe', ()),
    ('gl', '299', 'Groenlandia', ()),
    ('gr', '30', 'Grecia', ()),
    ('nl', '31', 'Países Bajos', ()),
    ('be', '32', 'Bélgica', ()),
    ('fr', '33', 'Francia', ()),
    ('es', '34', 'España', ()),
    ('gi', '350', 'Gibraltar', ()),
    ('pt', '351', 'Portugal', ()),
    ('lu', '352', 'Luxemburgo', ()),
    ('ie', '353', 'Irlanda', ()),
    ('is', '354', 'Islandia', ()),
    ('al', '355', 'Albania', ()),
    ('mt', '356', 'Malta', ()),
    ('cy', '357', 'Chipre', ()),
    ('fi', '358', 'Finlandia', ()),
    ('ax', '358', 'Islas Aland', ('18',)),
    ('bg', '359', 'Bulgaria', ()),
    ('hu', '36', 'Hungría', ()),
    ('lt', '370', 'Lituania', ()),
    ('lv', '371', 'Letonia', ()),
    ('ee', '372', 'Estonia', ()),
    ('md', '373', 'Moldavia', ()),
    ('am', '374', 'Armenia', ()),
    ('by', '375', 'Bielorrusia', ()),
    ('ad', '376', 'Andorra', ()),
    ('mc', '377', 'Mónaco', ()),
    ('sm', '378', 'San Marino', ()),
    ('ua', '380', 'Ucrania', ()),
    ('rs', '381', 'Serbia', ()),
    ('me', '382', 'Montenegro', ()),
    ('xk', '383', 'Kosovo', ()),
    ('hr', '385', 'Croacia', ()),
    ('si', '386', 'Eslovenia', ()),
    ('ba', '387', 'Bosnia y Herzegovina', ()),
    ('mk', '389', 'Macedonia del Norte', ()),
    ('it', '39', 'Italia', ()),
    ('va', '39', 'Ciudad del Vaticano', ('06698',)),
    ('ro', '40', 'Rumanía', ()),
    ('ch', '41', 'Suiza', ()),
    ('cz', '420', 'Chequia', ()),
    ('sk', '421', 'Eslovaquia', ()),
    ('li', '423', 'Liechtenstein', ()),
    ('at', '43', 'Austria', ()),
    ('gb', '44', 'Reino Unido', ()),
    ('gg', '44', 'Guernesey', ('1481', '7781', '7839', '7911')),
    ('im', '44', 'Isla de Man', ('1624', '74576', '7524', '7924', '7624')),
    ('je', '44', 'Jersey', ('1534', '7509', '7700', '7797', '7829', '7937')),
    ('dk', '45', 'Dinamarca', ()),
    ('se', '46', 'Suecia', ()),
    ('no', '47', 'Noruega', ()),
    ('sj', '47', 'Svalbard y Jan Mayen', ('79',)),
    ('pl', '48', 'Polonia', ()),
    ('de', '49', 'Alemania', ()),
    ('fk', '500', 'Islas Malvinas', ()),
    ('bz', '501', 'Belice', ()),
    ('gt', '502', 'Guatemala', ()),
    ('sv', '503', 'El Salvador', ()),
    ('hn', '504', 'Honduras', ()),
    ('ni', '505', 'Nicaragua', ()),
    ('cr', '506', 'Costa Rica', ()),
    ('pa', '507', 'Panamá', ()),
    ('pm', '508', 'San Pedro y Miquelón', ()),
    ('ht', '509', 'Haití', ()),
    ('pe', '51', 'Perú', ()),
    ('mx', '52', 'México', ()),
    ('cu', '53', 'Cuba', ()),
    ('ar', '54', 'Argentina', ()),
    ('br', '55', 'Brasil', ()),
    ('cl', '56', 'Chile', ()),
    ('co', '57', 'Colombia', ()),
    ('ve', '58', 'Venezuela', ()),
    ('gp', '590', 'Guadalupe', ()),
    ('bl', '590', 'San Bartolomé', ()),
    ('mf', '590', 'San Martín', ()),
    ('bo', '591', 'Bolivia', ()),
    ('gy', '592', 'Guyana', ()),
    ('ec', '593', 'Ecuador', ()),
    ('gf', '594', 'Guayana Francesa', ()),
    ('py', '595', 'Paraguay', ()),
    ('mq', '596', 'Martinica', ()),
    ('sr', '597', 'Surinam', ()),
    ('uy', '598', 'Uruguay', ()),
    ('cw', '599', 'Curazao', ()),
    ('bq', '599', 'Caribe neerlandés', ('3', '4', '7')),
    ('my', '60', 'Malasia', ()),
    ('au', '61', 'Australia', ()),
    ('cc', '61', 'Islas Cocos', ('89162',)),
    ('cx', '61', 'Isla de Navidad', ('89164',)),
    ('id', '62', 'Indonesia', ()),
    ('ph', '63', 'Filipinas', ()),
    ('nz', '64', 'Nueva Zelanda', ()),
    ('sg', '65', 'Singapur', ()),
    ('th', '66', 'Tailandia', ()),
    ('tl', '670', 'Timor-Leste', ()),
    ('nf', '672', 'Isla Norfolk', ()),
    ('bn', '673', 'Brunéi', ()),
    ('nr', '674', 'Nauru', ()),
    ('pg', '675', 'Papúa Nueva Guinea', ()),
    ('to', '676', 'Tonga', ()),
    ('sb', '677', 'Islas Salomón', ()),
    ('vu', '678', 'Vanuatu', ()),
    ('fj', '679', 'Fiyi', ()),
    ('pw', '680', 'Palaos', ()),
    ('wf', '681', 'Wallis y Futuna', ()),
    ('ck', '682', 'Islas Cook', ()),
    ('nu', '683', 'Niue', ()),
    ('ws', '685', 'Samoa', ()),
    ('ki', '686', 'Kiribati', ()),
    ('nc', '687', 'Nueva Caledonia', ()),
    ('tv', '688', 'Tuvalu', ()),
    ('pf', '689', 'Polinesia Francesa', ()),
    ('tk', '690', 'Tokelau', ()),
    ('fm', '691', 'Micronesia', ()),
    ('mh', '692', 'Islas Marshall', ()),
    ('ru', '7', 'Rusia', ()),
    ('kz', '7', 'Kazajistán', ('33', '7')),
    ('jp', '81', 'Japón', ()),
    ('kr', '82', 'Corea del Sur', ()),
    ('vn', '84', 'Vietnam', ()),
    ('kp', '850', 'Corea del Norte', ()),
    ('hk', '852', 'RAE de Hong Kong (China)', ()),
    ('mo', '853', 'RAE de Macao (China)', ()),
    ('kh', '855', 'Camboya', ()),
    ('la', '856', 'Laos', ()),
    ('cn', '86', 'China', ()),
    ('bd', '880', 'Bangladés', ()),
    ('tw', '886', 'Taiwán', ()),
    ('tr', '90', 'Turquía', ()),
    ('in', '91', 'India', ()),
    ('pk', '92', 'Pakistán', ()),
    ('af', '93', 'Afganistán', ()),
    ('lk', '94', 'Sri Lanka', ()),
    ('mm', '95', 'Myanmar (Birmania)', ()),
    ('mv', '960', 'Maldivas', ()),
    ('lb', '961', 'Líbano', ()),
    ('jo', '962', 'Jordania', ()),
    ('sy', '963', 'Siria', ()),
    ('iq', '964', 'Irak', ()),
    ('kw', '965', 'Kuwait', ()),
    ('sa', '966', 'Arabia Saudí', ()),
    ('ye', '967', 'Yemen', ()),
    ('om', '968', 'Omán', ()),
    ('ps', '970', 'Territorios Palestinos', ()),
    ('ae', '971', 'Emiratos Árabes Unidos', ()),
    ('il', '972', 'Israel', ()),
    ('bh', '973', 'Baréin', ()),
    ('qa', '974', 'Catar', ()),
    ('bt', '975', 'Bután', ()),
    ('mn', '976', 'Mongolia', ()),
    ('np', '977', 'Nepal', ()),
    ('ir', '98', 'Irán', ()),
    ('tj', '992', 'Tayikistán', ()),
    ('tm', '993', 'Turkmenistán', ()),
    ('az', '994', 'Azerbaiyán', ()),
    ('ge', '995', 'Georgia', ()),
    ('kg', '996', 'Kirguistán', ()),
    ('uz', '998', 'Uzbekistán', ()),
)

_POR_PREFIJO = {}
for _iso, _prefijo, _nombre, _areas in PAISES:
    _POR_PREFIJO.setdefault(_prefijo, []).append((_iso, _nombre, _areas))


def _digitos(numero):
    texto = (numero or '').strip()
    if texto.startswith('00'):
        texto = texto[2:]
    return re.sub(r'\D', '', texto)


def pais_de_numero(numero):
    """{'iso': 'ec', 'nombre': 'Ecuador'} o None si el número no parece teléfono o su prefijo no está en la tabla."""
    digitos = _digitos(numero)
    if not MINIMO_DIGITOS <= len(digitos) <= MAXIMO_DIGITOS:
        return None
    for largo in (3, 2, 1):
        candidatos = _POR_PREFIJO.get(digitos[:largo])
        if not candidatos:
            continue
        nacional = digitos[largo:]
        for iso, nombre, areas in candidatos:
            if areas and any(nacional.startswith(area) for area in areas):
                return {'iso': iso, 'nombre': nombre}
        for iso, nombre, areas in candidatos:
            if not areas:
                return {'iso': iso, 'nombre': nombre}
        return None
    return None


def telefono_para_mostrar(contacto):
    """El teléfono que se muestra o se exporta: el escrito a mano en la ficha (`telefono_contacto`, solo contactos de
    red social) si lo hay; si no, lo de siempre (`numero_telefono` o `contacto_numero`). Solo lectura: nunca es el
    identificador de mensajería. No consulta la sesión, así sirve en listas sin consultas extra."""
    return getattr(contacto, 'telefono_contacto', '') or contacto.numero_telefono or contacto.contacto_numero or ''


def telefono_visible(contacto):
    """El teléfono que se muestra: en WhatsApp el del chat; en las redes sociales el escrito a mano en la ficha
    (`telefono_contacto`) o, en contactos de antes, un `numero_telefono` distinto del identificador de la red."""
    telefono = contacto.numero_telefono or ''
    if getattr(contacto.sesion, 'proveedor', '') in PROVEEDORES_TELEFONO:
        return telefono or contacto.contacto_numero or ''
    if getattr(contacto, 'telefono_contacto', ''):
        return contacto.telefono_contacto
    return telefono if telefono and _digitos(telefono) != _digitos(contacto.contacto_numero) else ''


def pais_de_contacto(contacto):
    """País del teléfono del contacto, o None. En WhatsApp el número del chat es el teléfono; en las redes sociales
    solo cuenta un teléfono escrito a mano (distinto del identificador de la red)."""
    if contacto is None:
        return None
    proveedor = getattr(getattr(contacto, 'sesion', None), 'proveedor', '') or ''
    telefono = contacto.numero_telefono or ''
    if proveedor in PROVEEDORES_TELEFONO:
        return pais_de_numero(telefono or contacto.contacto_numero)
    visible = telefono_visible(contacto)
    return pais_de_numero(visible) if visible else None
