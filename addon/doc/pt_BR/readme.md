# Remote over Tailscale

*Tradução feita com IA a partir do original em inglês.*

Acesso Remoto do NVDA diretamente entre os computadores da sua tailnet
[Tailscale](https://tailscale.com): sem servidor intermediário, sem portas abertas, sem chaves para
digitar. A política da tailnet decide quem pode controlar qual computador.

## O que é o Tailscale?

O Tailscale junta seus computadores em uma rede privada, uma tailnet, onde quer que estejam: em
casa, no trabalho ou numa conexão de celular. Cada computador entra com uma conta (Google,
Microsoft, GitHub e outras), o tráfego entre eles é criptografado de ponta a ponta e nada fica
aberto para a internet. A política da tailnet, editada em login.tailscale.com, diz quem pode
acessar o quê. É gratuito para uso pessoal. Veja [tailscale.com](https://tailscale.com).

## Requisitos

* NVDA 2026.1 ou posterior, com o Acesso Remoto ativado (Configurações do NVDA → Acesso remoto).
* Tailscale para Windows, conectado à mesma tailnet nos dois computadores.
* Uma regra (grant) do NVDA Remote na política da tailnet (veja abaixo).

## Uso

As opções do complemento ficam no submenu Tailscale, no fim do menu Acesso remoto do NVDA (menu
do NVDA → Ferramentas → Acesso remoto → Tailscale). Ele só aparece enquanto o Acesso Remoto
estiver ativado; ative em Configurações do NVDA → Acesso remoto.

* **Conectar a um computador Tailscale**: lista os computadores que você pode controlar.
  Pressione Enter em um deles. Para encerrar, use Desconectar no topo do menu Acesso remoto.
* **Permitir controle pelo Tailscale**: deixa as pessoas autorizadas controlarem este computador
  até você desativar ou o NVDA reiniciar. É anunciado quem conecta e desconecta.
* **Configurar a política da tailnet**: veja abaixo.

Em Definir comandos, na categoria Remote over Tailscale, você pode atribuir teclas para ativar
ou desativar Permitir controle e para informar o status (estado do Tailscale, se o controle é
permitido, quem está conectado). Nenhum dos dois tem tecla por padrão.

Observações:

* Se a política pedir confirmação, aparece uma pergunta Permitir/Negar. Sem resposta, é negado.
* Enquanto você controla outro computador, este para de aceitar conexões e retoma depois.
* Encerrar a sessão pelo menu Acesso remoto do NVDA pausa Permitir controle até você ativar de
  novo.
* O NVDA suporta uma sessão remota por vez, então o próprio diálogo Conectar dele fica
  indisponível enquanto Permitir controle estiver ativo.

## Configurações

Configurações do NVDA → Remote over Tailscale:

* **Permitir controle pelo Tailscale quando o NVDA iniciar**: vale a partir da próxima
  inicialização.
* **Segundos para aguardar uma resposta antes de negar um pedido para controlar este
  computador**: de 10 a 300, padrão 30.

## Política da tailnet

**Configurar a política da tailnet**, no menu, monta a regra a partir de algumas perguntas: seus
próprios computadores, ou ajudantes e as pessoas que eles ajudam; se deve pedir confirmação; se
deve listar computadores offline. Depois:

* **Copiar e abrir o editor de políticas**: cole a regra no fim da lista `"grants"` e salve. Se
  não houver lista `"grants"`, envolva a regra com `"grants": [ ... ],`.
* **Mostrar o texto da regra**: para ler antes.
* **Aplicar por mim**: precisa de um token de acesso à API de um Owner, Admin ou Network admin da
  tailnet (página Keys; 1 dia basta). O complemento só adiciona o que falta, mantém o resto do
  arquivo intacto, pede ao Tailscale para validar e pergunta antes de salvar. O token é usado uma
  vez e nunca é salvo. Não está disponível quando a política é gerenciada fora do console de
  administração (por exemplo, em git).

Quando várias regras se aplicam, o computador pergunta se qualquer uma delas pedir confirmação,
então uma regra sem confirmação não anula outra que peça.

### Manualmente

```json
// Controlar seus próprios computadores sem ser perguntado.
{
  "src": ["autogroup:member"],
  "dst": ["autogroup:self"],
  "ip":  ["tcp:6838"],
  "app": {"ruiandrebatista.com/cap/nvda-remote": [{"confirm": false}]}
},
// Ajudantes podem controlar os computadores da família; o familiar precisa aceitar.
{
  "src": ["group:helpers"],
  "dst": ["alice@example.com", "bob@example.com"],
  "ip":  ["tcp:6838"],
  "app": {"ruiandrebatista.com/cap/nvda-remote": [{"confirm": true}]}
},
// Opcional: listar esses computadores para os ajudantes mesmo quando estão offline.
{
  "src": ["alice@example.com", "bob@example.com"],
  "dst": ["group:helpers"],
  "ip":  ["icmp"],
  "app": {"ruiandrebatista.com/cap/nvda-remote": [{"role": "controllable"}]}
},
```

* Uma regra que permite controle precisa de `"ip": ["tcp:6838"]`; `confirm` é `true` por padrão.
* `autogroup:self` abrange computadores conectados por uma pessoa, não os que têm tags.
* Computadores compartilhados de outra tailnet precisam de uma regra que os indique. Quem conecta
  por trás de um subnet router é recusado.

## Por que não usar o Conectar do próprio NVDA?

O Conectar do NVDA já consegue alcançar um computador pelo endereço Tailscale: em um computador
você hospeda numa porta e no outro conecta ao endereço `100.x` com a chave. O complemento
acrescenta:

* uma lista dos computadores que você pode controlar, em vez de digitar endereços e chaves;
* admissão por quem você é no Tailscale, conforme a política permite, em vez de qualquer pessoa
  que saiba a chave;
* uma pergunta Permitir/Negar para a pessoa no computador, se a política pedir;
* escuta somente no endereço Tailscale; o modo de hospedagem do NVDA escuta em todas as redes do
  computador;
* uma chave nova a cada vez, nunca digitada nem compartilhada.

## Segurança

O Acesso Remoto do NVDA normalmente se encontra num servidor intermediário (ou numa porta aberta
no modo de hospedagem), e qualquer pessoa com o servidor e a chave pode entrar; os certificados
TLS são aceitos no primeiro uso. Este complemento, em vez disso:

* escuta somente no endereço Tailscale do computador (porta 6838). Por trás, o complemento roda o
  próprio servidor intermediário do NVDA vinculado a 127.0.0.1 e ::1, então só este computador
  consegue alcançá-lo;
* identifica cada pessoa que conecta pelo Tailscale (computador e usuário) e só admite quem a
  política autoriza, antes de qualquer dado do NVDA ser trocado; conexões do próprio computador
  são recusadas;
* cria uma chave de canal aleatória nova sempre que o controle é permitido, entregue só a quem é
  admitido;
* conta com o WireGuard para criptografar e autenticar os computadores. O TLS do NVDA Remote roda
  por dentro, sem verificação de certificados, porque o Tailscale já verificou o outro lado;
* não faz nada nas telas de login e do UAC.

Você está confiando no Tailscale, nos administradores da sua tailnet (quem pode editar a política
pode dar acesso a si mesmo), nas pessoas que a política autoriza e nos dispositivos delas.

O complemento não guarda chaves nem senhas. Ele se comunica com o cliente Tailscale local e com
os computadores aos quais você se conecta; Aplicar por mim também chama a API do Tailscale com o
token que você colar.

## Solução de problemas

* **O Tailscale não está em execução / precisa entrar na conta**: abra o Tailscale pela área de
  notificação.
* **Nenhum computador compartilhado com você**: a política precisa de uma regra, e o outro
  computador precisa estar com Permitir controle ativado.
* **O Firewall do Windows está bloqueando o NVDA**: existe uma regra de entrada que bloqueia o
  nvda.exe, geralmente de um aviso do firewall que foi fechado. Exclua ou desative a regra em
  Firewall do Windows Defender → Regras de Entrada.
* **Indisponível nesta versão do NVDA**: o código interno de Acesso Remoto do NVDA mudou;
  atualize o complemento.

## Como este complemento foi feito

A maior parte deste complemento foi escrita com um assistente de programação de IA (Claude),
dirigido por um desenvolvedor experiente que revisou à mão o caminho crítico: quem pode se
conectar, o tratamento das identidades do Tailscale e dos tokens de API, e as alterações na
política da tailnet. Por favor, relate problemas.
