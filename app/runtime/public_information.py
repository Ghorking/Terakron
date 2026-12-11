"""Public informational pages contain no account or workspace data."""
from html import escape
from urllib.parse import quote

ORIGIN = "https://terakron.com.br"
PAGES = {
    "/conheca": ("Controle financeiro pessoal e orçamento familiar", "Organize receitas e despesas, acompanhe cartões e planeje o orçamento familiar no TeraKron.", [
        ("Comece pelo extrato", "Registre o saldo inicial de uma conta. Depois acompanhe entradas, saídas e previsões do mês."),
        ("Acompanhe seu patrimônio", "Compare os saldos registrados por conta ou consulte o consolidado no período escolhido.")]),
    "/recursos/cartoes": ("Cartões e faturas", "Confira em qual fatura cada compra entra e acompanhe as parcelas.", [
        ("Encontre a fatura", "Selecione o cartão e o mês. Ao registrar uma compra, confira a primeira fatura e a quantidade de parcelas."),
        ("Confira o pagamento", "Compare o total da fatura com o extrato do cartão antes de registrar o pagamento.")]),
    "/guias/orcamento-mensal": ("Como montar um orçamento mensal", "Defina limites por categoria e compare as despesas realizadas com sua meta.", [
        ("Escolha o mês", "Separe as despesas por categoria e atribua um limite para cada uma."),
        ("Compare com o realizado", "Confira quanto ainda cabe em cada categoria. Se o realizado superar a meta, revise os gastos restantes do mês.")]),
    "/contato": ("Fale com o TeraKron", "Encontre o suporte do aplicativo e os canais para pedidos sobre seus dados.", []),
}
PRIVACY = ("Solicitar acesso aos meus dados", "Solicitar correção dos meus dados", "Solicitar exportação dos meus dados")
PUBLIC_PAGE_ASSETS = ('/beta.css', '/brand-logo.svg', '/inter-variable.woff2', '/abertura.css')

def public_assets(production):
    assets = {}
    for path, (title, summary, sections) in PAGES.items():
        content = "".join(f"<h2>{heading}</h2><p>{body}</p>" for heading, body in sections)
        if path == "/contato":
            content += '<p><a href="mailto:suporte@terakron.com.br">Enviar mensagem ao suporte</a></p><h2>Privacidade</h2><p>Indique o pedido desejado. Aguarde as orientações para confirmar sua identidade. Preserve sua senha e seus códigos de acesso.</p>'
            for label in PRIVACY:
                content += f'<p><a href="mailto:suporte@terakron.com.br?subject={quote(label)}">{label}</a></p>'
        links = " · ".join(f'<a href="{dest}">{name}</a>' for dest, (name, _, _) in PAGES.items() if dest != path)
        canonical = ORIGIN + path
        application = path == "/conheca"
        schema = f' itemscope itemtype="https://schema.org/WebApplication" itemid="{canonical}"' if application else ""
        metadata = f'<meta itemprop="applicationCategory" content="FinanceApplication"><link itemprop="url" href="{canonical}">' if application else ""
        name = ' itemprop="name"' if application else ""
        description = ' itemprop="description"' if application else ""
        page = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title} | TeraKron</title><meta name="description" content="{escape(summary)}"><link rel="canonical" href="{canonical}"><link rel="stylesheet" href="/beta.css"></head><body><main class="panel"{schema}>{metadata}<header><img src="/brand-logo.svg" width="150" height="48" alt="TeraKron"><p>Organize. Proteja. Cresça.</p></header><h1>{title}</h1><p{description}>{summary}</p>{content}<nav aria-label="Conheça o aplicativo">{links}</nav><p><a href="/"><span{name}>TeraKron</span> · Acessar minha conta</a></p></main></body></html>"""
        assets[path] = ("text/html; charset=utf-8", page.encode())
    robots = "User-agent: *\nDisallow: /\n"
    if production:
        crawlable = ('/', *PAGES, *PUBLIC_PAGE_ASSETS, '/sitemap.xml')
        robots += "".join(f"Allow: {p}$\n" for p in crawlable) + f"Sitemap: {ORIGIN}/sitemap.xml\n"
        urls = "".join(f"<url><loc>{ORIGIN}{path}</loc></url>" for path in ("/", *PAGES))
        assets["/sitemap.xml"] = ("application/xml", f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'.encode())
    assets["/robots.txt"] = ("text/plain; charset=utf-8", robots.encode())
    return assets
