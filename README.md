# Disparador de WhatsApp

Script que lê uma planilha de contatos (empresas sem site) e envia uma mensagem de prospecção pelo seu WhatsApp Web, um contato por vez, com intervalo aleatório entre os envios.

> **Atenção:** o WhatsApp proíbe automação e mensagens em massa não solicitadas. Os intervalos e o limite diário reduzem o risco, mas o número pode ser bloqueado. Use por sua conta e risco.

## Instalação (Windows)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
copy .env.example .env      # depois edite o .env
```

Edite `mensagens.txt` (troque `[SEU NOME]`) e o `.env` (principalmente `MEU_NUMERO_TESTE`).

## Uso

```powershell
python disparador.py contatos.csv --simular    # não envia nada, mostra cada mensagem
python disparador.py contatos.csv --teste      # envia 1 mensagem real só para MEU_NUMERO_TESTE
python disparador.py contatos.csv              # envio real
python disparador.py contatos.xlsx --limite 30 # no máximo 30 envios nesta execução
python disparador.py contatos.csv --incluir-com-site
```

Na primeira execução real o navegador abre com o QR code. Escaneie pelo celular (Aparelhos conectados) e a sessão fica salva em `perfil_whatsapp/`. Nas próximas, já entra logado.

**Ctrl+C** uma vez: termina depois do envio atual. Duas vezes: sai na hora. Rodar de novo continua de onde parou.

## Planilha

CSV (separador `,` `;` ou tab) ou XLSX. As colunas são reconhecidas pelo nome, sem diferenciar maiúsculas e acentos (também por prefixo, ex.: "Nome Fantasia"):

| Campo | Nomes aceitos | |
|---|---|---|
| nome | nome, name, title, empresa | obrigatório |
| telefone | telefone, phone, celular, whatsapp | obrigatório |
| site | site, website | opcional; quem tem site é pulado |
| cidade | cidade, city, municipio | opcional |
| categoria | categoria, category, ramo, segmento | opcional |

Telefones: só celulares brasileiros. Coloca o `55` se faltar e o 9º dígito quando o número vem com 8 dígitos após o DDD começando com 6–9. Fixos (2–5) e números inválidos são registrados como `INVALIDO` com o motivo.

## Mensagens (`mensagens.txt`)

Variações separadas por uma linha só com `---`. Uma é sorteada por contato.

- Spintax: `{Olá|Oi|Bom dia}` (pode aninhar).
- Variáveis: `{{nome}}`, `{{cidade}}`, `{{categoria}}`. Se o contato não tiver o valor, a variável some sem deixar espaço sobrando.

## Regras

- **Nunca envia duas vezes:** todo resultado vai para `enviados.csv`. Números com `ENVIADO` ou `SEM_WHATSAPP` não são contatados de novo, em nenhuma planilha. `FALHOU` é tentado de novo na próxima execução.
- **Intervalo:** aleatório entre `INTERVALO_MIN` e `INTERVALO_MAX` segundos, mais uma pausa de 5 a 10 min a cada 10 envios.
- **Limite diário:** `LIMITE_DIARIO` envios por dia (contados no `enviados.csv`).
- **Horário:** só envia de segunda a sexta, dentro das janelas de `HORARIOS` (ex.: `08:00-12:00,14:00-16:00`, horário de Brasília). Se a janela fechar no meio, encerra. `--simular` e `--teste` ignoram o horário.
- **`--teste`** usa a primeira linha válida da planilha para preencher as variáveis. O envio fica registrado como `[TESTE]` e não conta no limite nem bloqueia contatos.

`enviados.csv` tem as colunas `data_hora, telefone, nome, cidade, status, variacao, erro`. Status: `ENVIADO`, `FALHOU`, `SEM_WHATSAPP`, `INVALIDO`, `PULADO_TEM_SITE`, `PULADO_DUPLICADO`.

## Comando `disparador` (de qualquer terminal)

A pasta do projeto está no PATH do usuário, e o [disparador.cmd](disparador.cmd) já usa o Python do `.venv`. Em qualquer terminal novo, de qualquer pasta:

```powershell
disparador --assistido     # modo assistido
disparador --simular       # mostra o que faria
disparador --teste         # 1 mensagem para MEU_NUMERO_TESTE
disparador                 # envio automático
```

Para configurar em outro computador: `[Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path","User") + ";<pasta do projeto>", "User")` e abra um terminal novo.

## Modo assistido (você envia)

```powershell
disparador --assistido                         # usa PLANILHA do .env
disparador contatos.csv --assistido --limite 10
```

Também dá para abrir com duplo clique no [assistido.bat](assistido.bat).

O script abre a conversa do próximo contato no WhatsApp Web com a mensagem **já escrita**. Você confere (pode editar) e aperta **Enter na janela do WhatsApp** para enviar. O script percebe o envio, registra no `enviados.csv` e abre o próximo.

No terminal, digite e aperte Enter:
- `p`: pular este contato agora (ele volta numa próxima vez)
- `x`: nunca enviar para ele (registrado como `DESCARTADO`)
- `s`: sair

Valem o limite diário, o "nunca enviar duas vezes" e um intervalo mínimo de `INTERVALO_MIN` segundos entre um envio e o próximo. O horário comercial não é exigido, porque quem envia é você. Não rode junto com o envio automático: os dois usam o mesmo WhatsApp Web.

## Envio automático (Agendador de Tarefas)

Sem informar arquivo, o script usa `PLANILHA` do `.env`. O [executar.bat](executar.bat) roda assim e grava a saída em `disparo.log`. O [executar-oculto.vbs](executar-oculto.vbs) chama o `.bat` sem janela de console, para ela não ser fechada sem querer. Só o Chromium aparece: não clique nem digite nele enquanto estiver enviando.

Duas tarefas no Agendador de Tarefas do Windows chamam o `executar-oculto.vbs` de segunda a sexta: **Disparador WhatsApp 08h00** e **Disparador WhatsApp 14h00**. O computador precisa estar ligado e com o usuário logado. Se estiver desligado no horário, a tarefa roda quando ligar (e só envia se ainda estiver dentro da janela).

```powershell
Disable-ScheduledTask -TaskName "Disparador WhatsApp*"   # pausar
Enable-ScheduledTask  -TaskName "Disparador WhatsApp*"   # retomar
Unregister-ScheduledTask -TaskName "Disparador WhatsApp*" -Confirm:$false   # remover
```

## API oficial do WhatsApp Business (`MODO_ENVIO=api`)

Envia pela Cloud API da Meta em vez do navegador ([whatsapp_api.py](whatsapp_api.py)). Histórico, limite diário, horários e "nunca enviar duas vezes" continuam iguais.

> A política da Meta exige que o contato tenha **autorizado (opt-in)** receber mensagens da sua empresa. Enviar para listas frias leva a bloqueios, queda de qualidade e suspensão do número.

- A primeira mensagem precisa ser um **modelo aprovado** no WhatsApp Manager. O `mensagens.txt` não é usado nesse modo. As variáveis `{{1}}`, `{{2}}`... do modelo recebem, em ordem, os campos de `WHATSAPP_TEMPLATE_PARAMETROS` (ex.: `nome`).
- `ENVIADO` significa **aceito pela API**. A entrega e a leitura aparecem no WhatsApp Manager (o script não tem webhook).
- Erros que afetam todos os envios (token expirado, modelo inexistente, conta bloqueada, limite por spam) param a execução na hora.
- `--simular` mostra o modelo e os parâmetros de cada contato. `--teste` envia o modelo para `MEU_NUMERO_TESTE` (em modo de desenvolvimento, esse número precisa estar na lista de destinatários do app).

## Se parar de funcionar

O WhatsApp Web muda o HTML de vez em quando. Os seletores estão todos no topo de [whatsapp.py](whatsapp.py). Ajuste-os ali.

## Testes

```powershell
python -m pytest
```
