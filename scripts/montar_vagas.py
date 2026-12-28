#!/usr/bin/env python3
"""Monta o vagas.json da página pública de vagas da Made People.

Uso: python3 -I scripts/montar_vagas.py <arquivo_vagas_abertas> <vagas.json>

<arquivo_vagas_abertas>: saída do db_query (coleção "vagas", status "Aberta"),
uma vaga por linha em JSON ({"id":..., "data": {...}}), com ou sem texto antes do "{".

O script reescreve <vagas.json> com as vagas abertas (inclui as novas, tira as que
saíram e atualiza as que mudaram) e imprime um relatório em JSON com o que mudou.
Só entra na página o que pode ser público: atividades, requisitos, diferenciais,
benefícios e local de trabalho (só cidade). Nunca salário, valores, endereço,
nome do cliente ou critério discriminatório.
"""
import json
import re
import sys
import unicodedata

SECOES = [
    ('Atividades', r'ativid|responsab|atribui|principais|o que (voc[eê]|vai) fa|rotina|objetivo|desafio'),
    ('Requisitos', r'requisit|perfil|qualifica|pr[eé]-?requis|exig|necess[aá]ri|forma[cç][aã]o'),
    ('Diferenciais', r'diferen|desej[aá]v|ser[aá] um plus|plus'),
    ('Benefícios', r'benef[ií]c|oferecemos|pacote'),
    ('Local de trabalho', r'^local|local de trabalho|endere|onde'),
]
SECOES_AR = ('Atividades', 'Requisitos', 'Diferenciais')
CAMPOS_AR = ('requisitos',)
PROIBIDO = re.compile(r'R\$|\bsal[áa]ri|\bremunera|\bvencimento|\bcomiss[ãa]o de \d|\b\d+[.,]?\d*\s*(mil|reais)\b', re.I)
CEP = re.compile(r'\b\d{5}-?\d{3}\b')
ENDERECO = re.compile(r'\b(rua|r\.|av\.?|avenida|alameda|al\.|estrada|rodovia|travessa|pra[çc]a)\s+[^,\n]*\d', re.I)
DISCRIM = re.compile(r"(\b\d{2}\s*(a|e|até|-)\s*\d{2}\s*anos\b|\b(até|acima de|abaixo de|no máximo|no mínimo)\s+\d{2}\s+anos\b|\bfaixa et[áa]ria\b|\bidade\b|\bjove(m|ns)\b|\bsexo(\s+(masculino|feminino))?\b|\bsomente (homens|mulheres)\b|\bpreferencialmente (homem|mulher|masculino|feminino)\b|\bvaga (masculina|feminina)\b|\bestado civil\b|\bsolteir[oa]s?\b|\bcasad[oa]s?\b|\bsem filhos\b|\bque n[ãa]o tenha filhos\b|\bboa apar[eê]ncia\b|\breligi[ãa]o\b|\bevang[ée]lic[oa]s?\b|\bcat[óo]lic[oa]s?\b|\bra[çc]a\b|\bcor da pele\b|\bn[ãa]o (gestante|gr[áa]vida)\b|\bnacionalidade brasileira\b)", re.I)


def ler_vagas(caminho):
    out = []
    with open(caminho, encoding='utf-8') as f:
        for linha in f:
            i = linha.find('{')
            if i < 0:
                continue
            try:
                d = json.loads(linha[i:])
            except ValueError:
                continue
            if isinstance(d, dict) and 'id' in d and isinstance(d.get('data'), dict):
                out.append(d)
    return out


def sem_acento(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')


def codigo(vid):
    a = re.sub(r'[^A-Za-z0-9]', '', vid)
    return 'MP-' + a[-5:].upper()


def cidade_de(local):
    s = str(local or '').strip()
    if not s:
        return ''
    s = CEP.sub('', s)
    m = list(re.finditer(r'([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s\.\']{1,40}?)\s*[/\-–—]\s*([A-Z]{2})\b', s))
    if m:
        c = m[-1].group(1).strip(' ,.-')
        c = re.sub(r'^(bairro|centro|jardim|jd\.?|vila|parque)\b.*?,\s*', '', c, flags=re.I).strip()
        sep = '/' if '/' in m[-1].group(0) else ' - '
        return c + sep + m[-1].group(2)
    partes = [p.strip() for p in re.split(r'[,;\n]', s) if p.strip()]
    partes = [p for p in partes if not re.search(r'\d', p) and not re.match(r'(rua|av|avenida|alameda|estrada|bairro)\b', p, re.I)]
    return partes[-1] if partes else ''


def titulo_secao(linha):
    t = re.sub(r'^[\s*#•\-–—]+|[*#\s]+$', '', linha).strip()
    if not t.endswith(':'):
        return None
    base = sem_acento(t[:-1].strip().lower())
    for nome, padrao in SECOES:
        if re.search(sem_acento(padrao), base):
            return nome
    return '__outra__'


def secoes_de(texto, cargo=''):
    """Divide um texto em seções pelos títulos terminados em ':'."""
    secs, atual = {}, None
    for bruta in str(texto or '').split('\n'):
        linha = bruta.strip()
        if not linha:
            continue
        t = titulo_secao(linha)
        if t:
            atual = t
            secs.setdefault(atual, [])
            continue
        m = re.match(r'^[\s*#•\-–—]*([A-Za-zÀ-ÿ /]{3,40}):\s*(.+)$', linha)
        if m:
            t = titulo_secao(m.group(1) + ':')
            if t and t != '__outra__':
                atual = t
                partes = [p.strip(' .') for p in re.split(r';|\s\|\s', m.group(2)) if p.strip(' .')]
                secs.setdefault(atual, []).extend(p[:1].upper() + p[1:] for p in partes)
                continue
            if re.search(r'jornada|hor[áa]rio|escala|sal[áa]ri|remunera|contrata|empresa|sobre|cliente|endere|contato|obs', sem_acento(m.group(1).lower())):
                atual = '__outra__'
                continue
            # título que não é seção (ex.: "Marketing digital: ..."): a linha toda é conteúdo
            if atual in (None, '__outra__'):
                atual = '__sem_titulo__'
            secs.setdefault(atual, []).append(linha.strip(' -•*'))
            continue
        item = re.sub(r'^[\-–—•*·\d]+[.)]?\s+', '', linha).strip()
        if not item:
            continue
        if atual is None:
            # a primeira linha solta costuma ser o título da vaga (ex.: "Consultor Comercial")
            if not secs and ((len(item.split()) <= 8 and not re.search(r'[.;:]', item)) or (cargo and sem_acento(item.lower()).startswith(sem_acento(str(cargo).lower())[:25]))):
                atual = '__sem_titulo__'
                secs[atual] = []
                continue
            atual = '__sem_titulo__'
        secs.setdefault(atual, []).append(item)
    return secs


def limpar(itens, v, cidade, alertas, cod):
    cliente = str(v.get('cliente') or '').strip()
    out = []
    for it in itens:
        x = it
        if DISCRIM.search(x):
            alertas.append({'cod': cod, 'cargo': v.get('cargo'), 'linha': x})
            continue
        x = re.sub(r'\s*(\bde\s+|\bno valor de\s+)?R\$\s?[\d.,]+(\s*(por|/|ao|a)\s*(m[eê]s|dia|semana))?', '', x, flags=re.I).strip(' :-–,')
        if PROIBIDO.search(x) or not x:
            continue
        x = CEP.sub('', x)
        if ENDERECO.search(x):
            x = ENDERECO.sub(cidade or 'na região', x)
        if cliente and len(cliente) >= 3:
            x = re.sub(re.escape(cliente), 'empresa parceira', x, flags=re.I)
        x = re.sub(r'\s{2,}', ' ', x).strip(' ,;')
        if x and x not in out:
            out.append(x)
    return out


def _partir(txt, seps, virgula):
    partes, atual, prof = [], '', 0
    for i, ch in enumerate(txt):
        if ch in '([':
            prof += 1
        elif ch in ')]':
            prof = max(0, prof - 1)
        corta = prof == 0 and (ch in seps or (virgula and ch == ',' and not (i + 1 < len(txt) and txt[i + 1].isdigit())))
        if corta:
            partes.append(atual); atual = ''
            continue
        atual += ch
    partes.append(atual)
    return [p for p in partes if p.strip()]


def dividir_beneficios(ben):
    """Separa os benefícios por linha ou ';' (ou por vírgula, se for uma linha só), fora de parênteses."""
    partes = _partir(ben, '\n;', False)
    if len(partes) <= 1:
        partes = _partir(ben, '\n;', True)
    out = []
    for p in partes:
        p = re.sub(r'^[\-–—•*·]+\s*|^e\s+', '', p.strip()).strip(' .')
        if p:
            out.append(p[:1].upper() + p[1:])
    return out


def ultima_mudanca(v, campos):
    ult = ''
    for h in v.get('historico') or []:
        if any((m or {}).get('k') in campos for m in (h.get('mudancas') or [])):
            ult = max(ult, str(h.get('em') or ''))
    return ult


def mudou_depois(v, campos, desde):
    """True se algum dos campos mudou depois da última vez que a divulgação foi feita."""
    desde = max(str(desde or ''), ultima_mudanca(v, ('divulgacao',)))
    if not desde:
        return False
    return ultima_mudanca(v, campos) > desde


def montar(d, alertas):
    vid, v = d['id'], d['data']
    cod = codigo(vid)
    cidade = cidade_de(v.get('local'))
    div = v.get('divulgacao') or ''
    div_em = str(v.get('divulgacao_em') or '')
    s_div = secoes_de(div, v.get('cargo')) if div.strip() else {}
    usar_campos_ar = (not s_div) or mudou_depois(v, CAMPOS_AR, div_em)
    s_req = secoes_de(v.get('requisitos') or '')
    secs = []
    # Atividades, requisitos e diferenciais: da divulgação, ou dos campos da vaga se mudaram depois dela
    fonte = s_req if usar_campos_ar else s_div
    fonte = dict(fonte)
    sem = fonte.pop('__sem_titulo__', [])
    if sem and any(fonte.get(n) for n in SECOES_AR):
        # o que vem antes do primeiro título costuma ser a descrição das atividades
        fonte['Atividades'] = sem + fonte.get('Atividades', [])
        sem = []
    for nome in SECOES_AR:
        if fonte.get(nome):
            secs.append((nome, fonte[nome]))
    if sem:
        secs.append(('Atividades e requisitos', sem))
    # Benefícios: sempre do campo atual da vaga quando preenchido
    ben = str(v.get('beneficios') or '').strip()
    if ben:
        itens = dividir_beneficios(ben)
        itens = [re.sub(r'^[\-–—•*·]+\s*', '', p) for p in itens]
        secs.append(('Benefícios', itens))
    elif s_div.get('Benefícios'):
        secs.append(('Benefícios', s_div['Benefícios']))
    # Local de trabalho: só cidade e modalidade
    loc = [x for x in [cidade, v.get('modalidade') or ''] if x]
    if loc:
        secs.append(('Local de trabalho', [' · '.join(loc)]))
    final = []
    for nome, itens in secs:
        lim = limpar(itens, v, cidade, alertas, cod)
        if lim:
            final.append({'t': nome, 'itens': lim})
    return {'cod': cod, 'cargo': str(v.get('cargo') or '').strip(), 'cidade': cidade,
            'modalidade': v.get('modalidade') or '', 'contratacao': v.get('contratacao') or '', 'secs': final}


def main():
    if len(sys.argv) != 3:
        sys.exit('uso: montar_vagas.py <arquivo_vagas_abertas> <vagas.json>')
    vagas = [d for d in ler_vagas(sys.argv[1]) if (d['data'].get('status') or '') == 'Aberta']
    try:
        with open(sys.argv[2], encoding='utf-8') as f:
            antigo = {x['cod']: x for x in json.load(f)}
    except (OSError, ValueError):
        antigo = {}
    alertas = []
    novo = [montar(d, alertas) for d in vagas]
    novo.sort(key=lambda x: (x['cargo'].lower(), x['cod']))
    novos = {x['cod']: x for x in novo}
    rel = {
        'total': len(novo),
        'entraram': [{'cod': c, 'cargo': x['cargo']} for c, x in novos.items() if c not in antigo],
        'sairam': [{'cod': c, 'cargo': x['cargo']} for c, x in antigo.items() if c not in novos],
        'atualizadas': [],
        'discriminatorio_retirado': alertas,
        'sem_descricao': [{'cod': x['cod'], 'cargo': x['cargo']} for x in novo if not any(s['t'] != 'Local de trabalho' for s in x['secs'])],
    }
    for c, x in novos.items():
        if c in antigo and antigo[c] != x:
            campos = [k for k in ('cargo', 'cidade', 'modalidade', 'contratacao') if antigo[c].get(k) != x.get(k)]
            if antigo[c].get('secs') != x.get('secs'):
                campos.append('descrição')
            rel['atualizadas'].append({'cod': c, 'cargo': x['cargo'], 'mudou': campos})
    rel['mudou_algo'] = bool(rel['entraram'] or rel['sairam'] or rel['atualizadas'] or list(antigo) != list(novos))
    with open(sys.argv[2], 'w', encoding='utf-8') as f:
        json.dump(novo, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print(json.dumps(rel, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
