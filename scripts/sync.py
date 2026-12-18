"""SIGA -> PDF -> structured grade comparison. No personal data is published by default."""
import os, re, json, hashlib, tempfile, pathlib, subprocess, datetime
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / 'private-output'
URL = 'https://acadepol.policiacivil.sp.gov.br/siga/'

def required(name):
    value = os.environ.get(name, '').strip()
    if not value: raise RuntimeError(f'Configure o segredo {name} no GitHub Actions.')
    return value

def download_pdf(cpf, password, path):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(accept_downloads=True, locale='pt-BR')
        page = context.new_page()
        print("Iniciando acesso ao SIGA...", flush=True)

try:
    response = page.goto(
        URL,
        wait_until="commit",
        timeout=90000
    )

    print(
        f"Resposta inicial do servidor: "
        f"{response.status if response else 'não disponível'}",
        flush=True
    )

    page.wait_for_load_state(
        "domcontentloaded",
        timeout=30000
    )

except Exception as erro:
    print(
        f"Falha no carregamento do SIGA: "
        f"{type(erro).__name__}: {erro}",
        flush=True
    )
    raise
        page.get_by_text('CPF:', exact=False).wait_for(timeout=30000)
        # SIGA may change its form markup. Use visible fields, not brittle CSS classes.
        cpf_input = page.locator('input').filter(visible=True).first
        password_input = page.locator('input[type="password"]').first
        cpf_input.fill(cpf)
        password_input.fill(password)
        page.get_by_role('button', name=re.compile('login|entrar', re.I)).click()
        page.get_by_text('Área do Aluno', exact=True).wait_for(timeout=45000)
        page.get_by_text('Área do Aluno', exact=True).click()
        link = page.get_by_text('Ata de Notas', exact=True)
        link.wait_for(timeout=15000)
        # PDF may open as a browser download, a new tab, or a navigation.
        try:
            with page.expect_download(timeout=25000) as info:
                link.click()
            info.value.save_as(str(path))
        except Exception as exc:
            raise RuntimeError('O SIGA não iniciou um download detectável. Verifique se a ata abre em nova aba e ajuste o fluxo com autorização.') from exc
        browser.close()

def parse_pdf(path):
    # pdftotext -layout is available on Ubuntu runners after installing poppler-utils.
    text = subprocess.check_output(['pdftotext', '-layout', str(path), '-'], text=True)
    rows=[]
    for line in text.splitlines():
        m=re.match(r'^\s*(\d+)\.\s+(.+?)\s+(\d{3}\.\d{3}\.\d{3}-\d{2})\s+(.+)$',line)
        if not m: continue
        scores=re.findall(r'\d+,\d{2}',m.group(4))
        if len(scores)!=31: raise ValueError('Linha de notas inesperada; atualização cancelada.')
        rows.append({'nome':m.group(2).strip(),'notas':scores[:30],'media':scores[30]})
    if not rows: raise ValueError('Nenhuma nota reconhecida no PDF; atualização cancelada.')
    tail=text.split('1. APRENDIZAGEM PARTICIPATIVA',1)
    if len(tail)!=2: raise ValueError('Lista de disciplinas não encontrada.')
    subjects=re.findall(r'(?:^|\s)(\d{1,2})\.\s+(.+?)\s+\((\d{4})\)', '1. APRENDIZAGEM PARTICIPATIVA'+tail[1].replace('\n',' '))
    if len(subjects)!=30: raise ValueError('Quantidade inesperada de disciplinas.')
    return {'disciplinas':[x[1] for x in subjects], 'alunos':rows}

def main():
    cpf=required('SIGA_CPF'); password=required('SIGA_SENHA')
    with tempfile.TemporaryDirectory() as td:
        pdf=pathlib.Path(td)/'ata.pdf'
        download_pdf(cpf,password,pdf)
        if not pdf.read_bytes().startswith(b'%PDF'): raise ValueError('O arquivo recebido não é PDF.')
        data=parse_pdf(pdf)
    OUT.mkdir(exist_ok=True)
    # Keep results only as a private Actions artifact. Never commit names/grades to public Pages.
    output=OUT/'ata_notas.json'
    payload=json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2)+'\n'
    digest=hashlib.sha256(payload.encode()).hexdigest()
    output.write_text(payload,encoding='utf-8')
    print(f'PDF processado: {len(data["alunos"])} alunos; hash SHA256 dos dados: {digest}')
    print('Não publicado no GitHub Pages: notas individuais exigem proteção no servidor.')

if __name__=='__main__': main()
