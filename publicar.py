"""Publicador do Instagram @dgenny.ai (agenda nov-dez/agenda.json), via API do Composio.

Roda no GitHub Actions a cada 15 minutos.
  python publicar.py teste     -> confere chave, conta, todos os arquivos e legendas (não publica nada)
  python publicar.py publicar  -> publica tudo o que já venceu e ainda não saiu

Regras de segurança:
- Só publica na conta @dgenny.ai (confere o username antes).
- Nunca publica duas vezes: cada item publicado é gravado em nov-dez/publicados.json e enviado
  ao GitHub na hora (commit + push), antes de passar para o próximo.
- Item atrasado (o GitHub atrasou, ou uma rodada falhou) sai na rodada seguinte: atrasado, nunca perdido.
- Qualquer erro faz a rodada falhar (o GitHub manda e-mail e o workflow abre uma issue) e a próxima
  rodada, 15 minutos depois, tenta de novo.
"""
import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

API = "https://backend.composio.dev/api/v3"
REPO = os.environ.get("GITHUB_REPOSITORY", "anaamorim-glitch/dgenny-instagram-agenda")
BASE = f"https://raw.githubusercontent.com/{REPO}/main/"
BRT = dt.timezone(dt.timedelta(hours=-3))
AGENDA, PUBLICADOS = "nov-dez/agenda.json", "nov-dez/publicados.json"
INICIO = "2026-11-28"          # itens antes disso são da fase antiga e são ignorados
CONTA = "dgenny.ai"


def log(*a):
    print(*a, flush=True)


def chamar(metodo, caminho, corpo=None, tentativas=3):
    chave = os.environ.get("COMPOSIO_API_KEY")
    if not chave:
        raise RuntimeError("o segredo COMPOSIO_API_KEY não está configurado no repositório")
    for t in range(tentativas):
        req = urllib.request.Request(API + caminho, method=metodo,
                                     data=json.dumps(corpo).encode() if corpo is not None else None,
                                     headers={"x-api-key": chave, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            msg = f"HTTP {e.code} em {caminho}: {e.read().decode()[:400]}"
            if e.code < 500 or t == tentativas - 1:
                raise RuntimeError(msg)
            log("  tentando de novo:", msg)
        except urllib.error.URLError as e:
            if t == tentativas - 1:
                raise RuntimeError(f"rede: {e}")
        time.sleep(10 * (t + 1))


def conta_instagram():
    contas = chamar("GET", "/connected_accounts?toolkit_slugs=instagram&statuses=ACTIVE")["items"]
    if not contas:
        raise RuntimeError("nenhuma conta do Instagram ativa nesta chave do Composio")
    return contas[0]


def executar(conta, ferramenta, argumentos):
    r = chamar("POST", f"/tools/execute/{ferramenta}",
               {"connected_account_id": conta["id"], "user_id": conta.get("user_id"), "arguments": argumentos})
    if not r.get("successful"):
        raise RuntimeError(f"{ferramenta} falhou: {r.get('error')}")
    return r["data"]


def pega_id(d):
    return str(d.get("id") or (d.get("data") or {}).get("id") or "")


def arquivos(item):
    return [x for x in [item.get("imagem"), item.get("video"), item.get("capa")] + (item.get("imagens") or []) if x]


def url_ok(caminho):
    # o raw do GitHub entrega mp4 como application/octet-stream; os Reels de 03/11 e 06/11 saíram assim
    tipos = ("video/", "application/octet-stream") if caminho.endswith(".mp4") else ("image/jpeg",)
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + caminho, method="HEAD"), timeout=30) as r:
            return r.status == 200 and r.headers.get("Content-Type", "").startswith(tipos)
    except Exception:
        return False


def publicar_item(conta, ig, item):
    t, leg, alt = item["tipo"], item.get("legenda", ""), item.get("titulo", "")[:100]
    espera = 120
    if t == "post":
        c = executar(conta, "INSTAGRAM_POST_IG_USER_MEDIA", {"ig_user_id": ig, "image_url": BASE + item["imagem"], "caption": leg, "alt_text": alt})
    elif t == "story":
        c = executar(conta, "INSTAGRAM_POST_IG_USER_MEDIA", {"ig_user_id": ig, "image_url": BASE + item["imagem"], "media_type": "STORIES"})
    elif t == "carrossel":
        filhos = [pega_id(executar(conta, "INSTAGRAM_POST_IG_USER_MEDIA", {"ig_user_id": ig, "image_url": BASE + f, "is_carousel_item": True, "alt_text": alt})) for f in item["imagens"]]
        if not all(filhos):
            raise RuntimeError("algum slide do carrossel não gerou container")
        c = executar(conta, "INSTAGRAM_POST_IG_USER_MEDIA", {"ig_user_id": ig, "media_type": "CAROUSEL", "children": filhos, "caption": leg})
    elif t == "reels":
        c = executar(conta, "INSTAGRAM_POST_IG_USER_MEDIA", {"ig_user_id": ig, "video_url": BASE + item["video"], "media_type": "REELS", "cover_url": BASE + item["capa"], "share_to_feed": True, "caption": leg})
        espera = 300
    else:
        raise RuntimeError(f"tipo desconhecido: {t}")
    cid = pega_id(c)
    if not cid:
        raise RuntimeError(f"sem creation_id: {c}")
    p = executar(conta, "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH", {"ig_user_id": ig, "creation_id": cid, "max_wait_seconds": espera})
    mid = pega_id(p)
    if not mid:
        raise RuntimeError(f"publicação sem media_id: {p}")
    return mid


def registrar(publicados, item, mid):
    publicados.append({"id": item["id"], "media_id": mid, "publicado_em": dt.datetime.now(BRT).isoformat(timespec="minutes"), "obs": "GitHub Actions"})
    with open(PUBLICADOS, "w", encoding="utf-8") as f:
        json.dump(publicados, f, ensure_ascii=False, indent=1)
        f.write("\n")
    if os.environ.get("GITHUB_ACTIONS"):
        g = lambda *a: subprocess.run(["git", *a], check=False)
        g("add", PUBLICADOS)
        g("commit", "-m", f"Publicado {item['id']}")
        for _ in range(5):
            if subprocess.run(["git", "push"]).returncode == 0:
                return
            g("pull", "--rebase")
        raise RuntimeError(f"publicado ({mid}) mas não consegui gravar no GitHub; registre {item['id']} em publicados.json antes da próxima rodada")


def main(modo):
    agenda = json.load(open(AGENDA, encoding="utf-8"))
    publicados = json.load(open(PUBLICADOS, encoding="utf-8"))
    feitos = {p["id"] for p in publicados}
    agora = dt.datetime.now(BRT)
    chave_agora = (agora.date().isoformat(), agora.strftime("%H:%M"))
    ativos = [a for a in agenda if a["data"] >= INICIO and not a.get("pausado") and a["id"] not in feitos]
    ativos.sort(key=lambda a: (a["data"], a["hora"]))

    if modo == "arquivos":   # checagem local, sem chave: só arquivos e legendas
        ruins = [f"{a['id']}: {f}" for a in ativos for f in arquivos(a) if not url_ok(f)]
        log(f"{len(ativos)} itens; arquivos inacessíveis: {ruins or 'nenhum'}")
        return

    conta = conta_instagram()
    perfil = executar(conta, "INSTAGRAM_GET_USER_INFO", {"ig_user_id": "me"})
    ig = pega_id(perfil)
    usuario = perfil.get("username") or (perfil.get("data") or {}).get("username")
    log(f"Conta: @{usuario} (id {ig}) · agora {agora:%d/%m %H:%M} BRT · {len(ativos)} itens pendentes")
    if usuario != CONTA:
        raise RuntimeError(f"a conta conectada é @{usuario}, não @{CONTA}. Nada foi publicado.")

    if modo == "teste":
        problemas = []
        for a in ativos:
            for f in arquivos(a):
                if not url_ok(f):
                    problemas.append(f"{a['id']}: arquivo inacessível {f}")
            if a["tipo"] != "story" and not a.get("legenda"):
                problemas.append(f"{a['id']}: sem legenda")
            if a["tipo"] == "carrossel" and not 2 <= len(a["imagens"]) <= 10:
                problemas.append(f"{a['id']}: carrossel com {len(a['imagens'])} imagens")
            if a.get("legenda", "").count("#") > 30:
                problemas.append(f"{a['id']}: mais de 30 hashtags")
        for a in ativos[:5]:
            log(f"Próximo: {a['data']} {a['hora']} · {a['tipo']} · {a.get('titulo', '')}")
        if problemas:
            raise RuntimeError("Problemas na agenda:\n" + "\n".join(problemas))
        log(f"TESTE OK: {len(ativos)} itens conferidos, todos os arquivos acessíveis.")
        return

    vencidos = [a for a in ativos if (a["data"], a["hora"]) <= chave_agora]
    if not vencidos:
        log("Nada para publicar agora.")
        return
    erros = []
    for a in vencidos:
        atraso = "" if a["data"] == chave_agora[0] else f" (ATRASADO, era {a['data']} {a['hora']})"
        log(f"Publicando {a['id']} · {a['tipo']}{atraso}")
        try:
            mid = publicar_item(conta, ig, a)
        except Exception as e:
            erros.append(f"{a['id']}: {e}")
            log("  ERRO:", e)
            continue
        log(f"  PUBLICADO_OK media {mid}")
        registrar(publicados, a, mid)
    if erros:
        raise RuntimeError("Falhou:\n" + "\n".join(erros))


if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv) > 1 else "teste")
    except Exception as e:
        log("ERRO:", e)
        sys.exit(1)
