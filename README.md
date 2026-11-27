# Agenda do Instagram da dgenny (@dgenny.ai)

O que sai e quando: `nov-dez/agenda.json` (posts, carrosséis, Reels e stories). Artes em `nov-dez/midia/`.
O que já saiu: `nov-dez/publicados.json` (o robô nunca publica de novo um item que está aqui).

**Como publica:** o workflow `Publicar Instagram dgenny` roda no GitHub Actions a cada 15 minutos e publica,
pela API do Composio, todo item cujo horário já passou e que ainda não foi publicado. Se o GitHub atrasar ou
uma rodada falhar, o item sai na rodada seguinte (atrasado, nunca perdido).

**Se falhar:** abre uma issue "Falha ao publicar no Instagram" (chega por e-mail) e tenta de novo a cada 15 minutos.

**Pausar um item:** `"pausado": true` no item. **Pausar tudo:** desative o workflow em Actions.
**Postou à mão?** Registre o id em `nov-dez/publicados.json`, senão o robô posta de novo.
**Conferir sem publicar:** Actions > Publicar Instagram dgenny > Run workflow > modo `teste`.
