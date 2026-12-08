# Remote over Tailscale

*Tradução feita com IA a partir do original em inglês.*

Acesso remoto do NVDA diretamente entre os computadores da sua tailnet
[Tailscale](https://tailscale.com): sem servidor intermediário, sem portas abertas, sem chaves para
escrever. A política da tailnet decide quem pode controlar que computador.

## O que é o Tailscale?

O Tailscale junta os seus computadores numa rede privada, uma tailnet, estejam onde estiverem: em
casa, no trabalho ou numa ligação móvel. Cada computador inicia sessão com uma conta (Google,
Microsoft, GitHub e outras), o tráfego entre eles é cifrado de ponta a ponta e nada fica aberto
para a Internet. A política da tailnet, editada em login.tailscale.com, diz quem pode chegar a
quê. É gratuito para uso pessoal. Veja [tailscale.com](https://tailscale.com).

## Requisitos

* NVDA 2026.3 ou posterior, com o acesso remoto ativado (Configurações do NVDA → Acesso remoto).
* Tailscale para Windows, com sessão iniciada na mesma tailnet nos dois computadores.
* Uma regra (grant) do NVDA Remote na política da tailnet (ver abaixo).

## Utilização

As opções do extra estão no submenu Tailscale, no fim do menu Acesso remoto do NVDA (menu do NVDA
→ Ferramentas → Acesso remoto → Tailscale). Só aparece enquanto o acesso remoto estiver ativado;
ative-o em Configurações do NVDA → Acesso remoto.

* **Ligar a um computador Tailscale**: lista os computadores que pode controlar. Prima Enter
  sobre um. Para terminar, use Desligar no topo do menu Acesso remoto.
* **Permitir controlo através do Tailscale**: deixa as pessoas autorizadas controlar este
  computador até o desativar ou até o NVDA reiniciar. É anunciado quem se liga e desliga.
* **Configurar a política da tailnet**: ver abaixo.

Em Definir comandos, na categoria Remote over Tailscale, pode atribuir teclas para ativar ou
desativar Permitir controlo e para anunciar o estado (estado do Tailscale, se o controlo é
permitido, quem está ligado). Nenhum dos dois tem tecla por omissão.

Notas:

* Se a política pedir confirmação, aparece uma pergunta Permitir/Recusar. Sem resposta, é
  recusado.
* Enquanto controla outro computador, este deixa de aceitar ligações e retoma depois.
* Terminar a sessão no menu Acesso remoto do NVDA põe Permitir controlo em pausa até o voltar a
  ativar.
* O NVDA suporta uma sessão remota de cada vez, por isso o seu próprio diálogo Ligar não está
  disponível enquanto Permitir controlo estiver ativo.

## Configurações

Configurações do NVDA → Remote over Tailscale:

* **Permitir controlo através do Tailscale quando o NVDA iniciar**: aplica-se a partir do
  próximo início.
* **Segundos a esperar por uma resposta antes de recusar um pedido para controlar este
  computador**: 10 a 300, 30 por omissão.

## Política da tailnet

**Configurar a política da tailnet**, no menu, cria a regra a partir de algumas perguntas: os
seus próprios computadores, ou ajudantes e as pessoas que ajudam; se deve pedir confirmação; se
deve listar computadores offline. Depois:

* **Copiar e abrir o editor de políticas**: cole a regra no fim da lista `"grants"` e guarde. Se
  não houver lista `"grants"`, envolva a regra com `"grants": [ ... ],`.
* **Mostrar o texto da regra**: para a ler primeiro.
* **Aplicar por mim**: precisa de um token de acesso à API de um Owner, Admin ou Network admin da
  tailnet (página Keys; 1 dia chega). O extra só adiciona o que falta, mantém o resto do ficheiro
  intacto, pede ao Tailscale para o validar e pergunta antes de guardar. O token é usado uma vez e
  nunca é guardado. Não está disponível quando a política é gerida fora da consola de
  administração (por exemplo, em git).

Quando várias regras se aplicam, o computador pergunta se alguma delas pedir confirmação, por
isso uma regra sem confirmação não anula outra que a peça.

### À mão

```json
// Controlar os seus próprios computadores sem que seja perguntado.
{
  "src": ["autogroup:member"],
  "dst": ["autogroup:self"],
  "ip":  ["tcp:6838"],
  "app": {"ruiandrebatista.com/cap/nvda-remote": [{"confirm": false}]}
},
// Os ajudantes podem controlar os computadores da família; o familiar tem de aceitar.
{
  "src": ["group:helpers"],
  "dst": ["alice@example.com", "bob@example.com"],
  "ip":  ["tcp:6838"],
  "app": {"ruiandrebatista.com/cap/nvda-remote": [{"confirm": true}]}
},
// Opcional: listar esses computadores aos ajudantes mesmo quando estão offline.
{
  "src": ["alice@example.com", "bob@example.com"],
  "dst": ["group:helpers"],
  "ip":  ["icmp"],
  "app": {"ruiandrebatista.com/cap/nvda-remote": [{"role": "controllable"}]}
},
```

* Uma regra que permite controlo precisa de `"ip": ["tcp:6838"]`; `confirm` é `true` por omissão.
* `autogroup:self` abrange computadores com sessão iniciada por uma pessoa, não os que têm tags.
* Computadores partilhados de outra tailnet precisam de uma regra que os indique. Quem liga a
  partir de trás de um subnet router é recusado.

## Porquê não usar o Ligar do próprio NVDA?

O Ligar do NVDA já consegue chegar a um computador pelo seu endereço Tailscale: num computador
aloja-se numa porta e no outro liga-se ao endereço `100.x` com a chave. O extra acrescenta:

* uma lista dos computadores que pode controlar, em vez de escrever endereços e chaves;
* admissão por quem é no Tailscale, conforme a política permite, em vez de qualquer pessoa que
  saiba a chave;
* uma pergunta Permitir/Recusar para a pessoa no computador, se a política o pedir;
* escuta apenas no endereço Tailscale; o modo de alojamento do NVDA escuta em todas as redes do
  computador;
* uma chave nova de cada vez, nunca escrita nem partilhada.

## Segurança

O acesso remoto do NVDA normalmente encontra-se num servidor intermediário (ou numa porta aberta
no modo de alojamento), e qualquer pessoa com o servidor e a chave pode entrar; os certificados
TLS são aceites na primeira utilização. Este extra, em vez disso:

* escuta apenas no endereço Tailscale do computador (porta 6838). Por trás, o extra corre o
  próprio servidor intermediário do NVDA ligado a 127.0.0.1 e ::1, pelo que só este computador
  lhe consegue chegar;
* identifica cada pessoa que liga através do Tailscale (computador e utilizador) e só admite quem
  a política autoriza, antes de qualquer dado do NVDA ser trocado; ligações a partir do próprio
  computador são recusadas;
* cria uma chave de canal aleatória nova sempre que o controlo é permitido, entregue apenas a quem
  é admitido;
* conta com o WireGuard para cifrar e autenticar os computadores. O TLS do NVDA Remote corre por
  dentro, sem verificação de certificados, porque o Tailscale já verificou o outro lado;
* não faz nada nos ecrãs de início de sessão e do UAC.

Está a confiar no Tailscale, nos administradores da sua tailnet (quem pode editar a política pode
dar-se acesso a si próprio), nas pessoas que a política autoriza e nos seus dispositivos.

O extra não guarda chaves nem palavras-passe. Comunica com o cliente Tailscale local e com os
computadores a que se liga; Aplicar por mim também chama a API do Tailscale com o token que colar.

## Resolução de problemas

* **O Tailscale não está em execução / precisa de iniciar sessão**: abra o Tailscale a partir da
  área de notificação.
* **Não há computadores partilhados consigo**: a política precisa de uma regra, e o outro
  computador precisa de ter Permitir controlo ativado.
* **A Firewall do Windows está a bloquear o NVDA**: existe uma regra de entrada que bloqueia o
  nvda.exe, normalmente de um aviso da firewall que foi fechado. Elimine-a ou desative-a em
  Firewall do Windows Defender → Regras de Entrada.
* **Não disponível com esta versão do NVDA**: o código interno de acesso remoto do NVDA mudou;
  atualize o extra.

## Como este extra foi feito

A maior parte deste extra foi escrita com um assistente de programação de IA (Claude), dirigido
por um programador experiente que reviu à mão o caminho crítico: quem pode ligar-se, o tratamento
das identidades do Tailscale e dos tokens de API, e as alterações à política da tailnet. Por
favor, comunique problemas.
