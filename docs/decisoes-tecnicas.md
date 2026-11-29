# Sound Mine — Decisões Técnicas

Este documento registra as decisões técnicas relevantes do Sound Mine e os motivos de cada uma.

---

## DT01 — Estrutura do projeto

- `sound_mine.py` na raiz é o ponto de entrada e apenas chama `src/main.py`.
- Todo o código fica em `src/`:
  - `src/controllers`: modelo e definições dos menus (`menu_model.py`, `menu_navigator.py`, `main_menu.py`, `editor_menu.py`) e o formulário de configurações (`settings.py`).
  - `src/models`: gerenciamento das telas (`screen_manager.py`), os valores das configurações (`settings.py`), o player (`audio_player.py`) e as operações de edição (`audio_edit.py`).
  - `src/view`: telas, exibição, teclado, fala e mensagens.
- Testes em `tests/`, com `unittest` da biblioteca padrão.
- A versão do programa fica na variável global `SOUND_MINE_VER`, no ponto de entrada `sound_mine.py`, e é passada para `main(version)`. Nenhum arquivo de `src/` define a versão. Valor atual: `Sound Mine 0.1.0 DEV`.
- O código não leva comentários nem docstrings.

**Execução:** `python sound_mine.py`
**Testes:** `python -m unittest`

## DT02 — Sistema próprio de menus

O Sound Mine não utiliza barra de menus, menus suspensos, submenus nem listas nativas do Windows.

**Motivo:** listas e menus nativos fazem o leitor de tela anunciar "lista", "painel" ou o menu do sistema, e podem gerar leituras duplicadas. A mesma abordagem já foi validada no Over Drive.

**Como funciona:**

- O foco fica em um ponto de foco invisível dentro da janela (`FocusSink`, em `src/view/screen.py`), e não na própria janela. Os painéis não aceitam foco (`NoFocusPanel`).
- Todas as teclas chegam pelo `EVT_CHAR_HOOK` da janela e são traduzidas em comandos em um único lugar (`src/view/keys.py`). Isso garante a mesma navegação em todas as telas.
- O foco é devolvido com `wx.CallAfter` sempre que a janela é exibida ou reativada. Cada tela pode indicar outro destino para o foco (`focus_target`).

**Ponto de foco invisível:** se o foco ficasse na janela, o NVDA falaria o título sempre que o foco voltasse para ela (por exemplo, ao sair de uma caixa de edição). O título deve ser falado apenas quando a janela ganha o foco e no NVDA+T. O ponto de foco tem como nome um caractere invisível (U+200B), porque o NVDA ignora nomes formados só por espaços e, para um objeto sem nome, fala o tipo ("desconhecido").

**Exceção — controles nativos nas configurações:** a tela de configurações usa controles nativos do Windows nos campos em que o anúncio do próprio leitor de tela é necessário:

| Campo | Controle | Anúncio do NVDA |
|---|---|---|
| Valor digitado | `wx.TextCtrl` | "editável" |
| Percentual | `wx.Slider` | "controle deslizante" |
| Ativar ou desativar | `wx.CheckBox` | "caixa de seleção, marcada / não marcada" |
| Botões do formulário (por exemplo, Salvar e Cancelar) | `wx.Button` | "botão" |

- Cada campo tem o seu próprio controle, com um rótulo (`wx.StaticText`) logo antes dele, para o NVDA ler o nome do campo. Os botões não têm rótulo separado: o NVDA lê o texto do próprio botão.
- O foco passa para o controle novo antes de o anterior ser escondido. Reaproveitar o mesmo controle, ou escondê-lo com o foco ainda nele, faz o NVDA não anunciar o campo ou cortar a fala.
- Enquanto um controle nativo tem o foco, as teclas de edição passam direto para ele (`passes_key`). Tab, Ctrl+Tab, Enter e Esc continuam com o programa.
- Nos botões, nenhuma tecla passa direto para o controle. Enter executa a ação pelo programa (som de confirmação e depois a ação), e Espaço, letras e setas não têm efeito. O clique do mouse também executa a ação.
- Ao sair de um controle nativo para um campo do programa, a fala desse campo espera 150 ms (`ANNOUNCE_DELAY_MS`), para não ser cortada pela troca de foco.
- Os botões passaram a ser nativos porque essa espera causava um atraso perceptível na leitura ao ir, com Tab, do último campo de uma guia até Salvar. Com o `wx.Button`, o próprio NVDA anuncia o botão ao receber o foco, sem espera.
- Listas e seletor de guias continuam no sistema próprio, falados pelo programa. Por isso a espera ainda acontece com Shift+Tab do primeiro campo nativo de volta para o seletor de guias.
- O mesmo formulário é usado nos volumes do Fundo sonoro (DT07), com a opção `show_tab_selector=False`: sem seletor de guias, o primeiro campo já é um controle nativo, que recebe o foco ao abrir e é anunciado pelo próprio NVDA.
- Para quem enxerga, o item atual aparece em texto, com a posição (por exemplo, "Abrir arquivo (1 de 3)").

**Expansão:** um menu é uma lista de `MenuItem` dentro de um `Menu`. Para adicionar, remover ou reordenar opções, basta editar essa lista. A lógica de navegação não muda.

## DT03 — Regras de navegação

| Tecla | Comportamento |
|---|---|
| Setas para cima e para baixo | Navegam entre as opções, com o som de navegação. Não há navegação circular: nas pontas, toca o som de borda (`border`), como no DOSVOX, sem fala. Vale para todos os menus, inclusive a lista do editor. |
| Enter | Executa a opção selecionada. |
| Letra | Nos menus comuns, apenas seleciona a opção (`LetterMode.SELECT`). No editor, executa a opção diretamente (`LetterMode.ACTIVATE`), e a lista de opções só aparece pelas setas (DT07). |
| Esc | Volta à tela anterior. No menu principal, fecha o programa sem confirmação. No editor com alterações não salvas, abre a confirmação de saída (DT07). |
| F1 | Disponível apenas nos menus que declaram `has_help=True` (menus do editor). |
| F2, F3 e F4 | Controles do player (ver DT07). Nas outras telas, não fazem nada. |
| Alt, Aplicativos e Alt+Espaço | Bloqueadas, para não abrir o menu do sistema do Windows. Alt+F4 continua fechando o programa; com o editor aberto e alterações não salvas, abre antes a confirmação de saída (DT07). |
| Tab e Shift+Tab | Nas configurações, passam pelos campos. Nos menus, não fazem nada. |
| Ctrl+Tab e Ctrl+Shift+Tab | Nas configurações, trocam de guia. Nos menus, não fazem nada. |
| Setas para os lados, Home, End, Page Up, Page Down, Backspace e Espaço | Usadas pelos controles nativos das configurações. Nos menus, não fazem nada. No player, Espaço, setas para os lados, Home e End controlam a reprodução (DT07). |
| Números | Nos menus, funcionam como letras. Nas caixas de edição, são digitados. O teclado numérico também funciona. |

- Letras repetidas em um mesmo menu são recusadas ao montar o menu.
- Opções indisponíveis ficam ocultas (por exemplo, opções de edição sem arquivo aberto). Se a verificação de disponibilidade falhar, a opção também fica oculta.
- A opção Sair existe no menu principal e fecha o programa sem confirmação. A única confirmação de saída é a do editor com alterações não salvas (DT07).

## DT04 — Exibição das opções

- Nos menus comuns, a opção é exibida e falada sem o prefixo da letra (por exemplo, "Abrir arquivo").
- No editor, a opção é exibida e falada com o prefixo (por exemplo, "T - Tocar arquivo").

## DT05 — Fala e mensagens

**Fala:** feita pela biblioteca `accessible_output2` (versão 0.17), que fala pelo NVDA, pelo JAWS ou, na falta deles, pela voz do Windows (SAPI).

- Motivo da escolha: suporte a vários leitores de tela, licença MIT e uso já validado no Over Drive.
- Riscos: a biblioteca recebe poucas atualizações e carrega DLLs próprias.
- Proteções: a versão está fixada em `requirements.txt`. Se a fala não iniciar, o programa continua funcionando e avisa o usuário ao abrir.

**Mensagem de abertura:** ao abrir um menu, o programa fala e mostra a mensagem de abertura do menu (`intro`, ou o título quando não houver). Depois de 3 segundos (`MESSAGE_TIME_MS`), o texto sai da janela e o item atual é falado sem interromper a mensagem. Uma seta ou letra interrompe a mensagem imediatamente. Com a opção **Desativar dicas do programa** marcada, a mensagem de abertura é apenas o título do menu.

**Sons da interface:** abertura (`startup`), fechamento (`close`), navegação (`navigation`), confirmação (`confirme`) e borda do menu (`border`). Com a opção **Desativar sons da interface** marcada, `InterfaceSounds.enabled` fica falso e os sons de navegação, confirmação e borda deixam de tocar. Os sons de abertura e de fechamento sempre tocam (`ALWAYS_PLAYED`).

**Configurações em memória:** os valores ficam em um objeto `Settings` (`src/models/settings.py`), criado ao abrir o programa e guardado no `ScreenManager`. A tela de configurações altera apenas uma cópia (o formulário), que só é aplicada ao salvar. Ao abrir o programa, os valores vêm do arquivo de configurações, e ao salvar eles são gravados nele (DT12).

As regras de cada valor ficam todas no model (`src/models/settings.py`), para servir tanto ao formulário quanto à futura leitura das configurações:

- os padrões são os valores iniciais do `Settings`;
- as listas das opções ficam em `OPTIONS` (idioma, formato, canal e taxa de amostragem);
- as faixas dos números ficam em `RANGES`, por exemplo Memória em megabytes de 0 a 4096, com 0 = Automático.

O formulário (`src/controllers/settings.py`) usa essas definições e guarda só a apresentação: rótulo, sufixo, passo, se o campo é controle deslizante e o texto "Automático". O equivalente de Automático em megabytes (1024 MB, `DEFAULT_MEMORY_MB`) continua no player (DT08).

**Título da janela:** é sempre `SOUND_MINE_VER`, para que NVDA+T leia o nome e a versão do programa.

**Tipos de mensagem (`Announcer`):**

| Tipo | Uso | Exibição |
|---|---|---|
| `info` | Avisos comuns. Hoje, só "Configurações salvas." | Apenas falado |
| `error` | Erros | Caixa de diálogo com o título "Erro ao *operação*" |
| `done` | Operação de edição concluída (por exemplo, arquivo salvo) | Caixa de diálogo |

Erros em ações de menu são registrados no log (DT11) e anunciados ao usuário, sem fechar o programa. `Announcer.error` grava no log a operação e o tipo do erro, nunca o texto da mensagem (DT11).

**Falas diretas (sem caixa de diálogo):** algumas mensagens são faladas direto pelo `Speaker`, sem passar pelo `Announcer`:

| Mensagens | Onde | Interrompe a fala anterior? |
|---|---|---|
| Opção atual, valor do campo, resposta de uma tecla ("Pausado", "Reproduzindo", "Volume 50%", "Início do som", "Ponto memorizado em…") | Menus, configurações e player | Sim, porque é a resposta direta à tecla. |
| Pergunta e opção inicial das confirmações (DT09) | Confirmações | A pergunta interrompe, e a opção vem em seguida, sem interromper. |
| "Salvando o arquivo.", "Operação cancelada.", "O arquivo não foi salvo. O editor continua aberto." | Editor | Sim. |
| Troca de saída de som (DT10) | Qualquer tela | Não. É falada 300 ms depois da troca e também escrita na linha de estado. |
| "Qual sua opção?" ao voltar ao editor (DT07) | Editor | Não, com 150 ms de atraso. |

**Padronização dos erros (BUG04, etapa 2):**

- Os erros do programa herdam da exceção base `SoundMineError` (`src/models/errors.py`): `AudioLoadError`, `AudioSaveError` e `EditError`, que continua sendo também `ValueError`. A exceção guarda o motivo (`reason`, que é o `str(erro)`) e a orientação (`hint`). O texto mostrado é montado por `user_message`: motivo + orientação.
- `Announcer.error(mensagem, operação)` monta o título com `error_title`. O título diz onde o erro aconteceu, porque o NVDA lê o título antes da mensagem. A versão do programa saiu do título dos erros; ela continua no título da janela (NVDA+T). Sem operação, o título é apenas "Erro".
- Operações e títulos:

| Onde | Título |
|---|---|
| Abrir arquivo | Erro ao abrir arquivo |
| Remover (as três opções) | Erro ao remover trecho |
| Adição de áudio (leitura do arquivo e inserção) | Erro ao adicionar áudio |
| Fundo sonoro (leitura do arquivo e mistura) | Erro ao adicionar fundo sonoro |
| Desfazer sem alterações | Erro ao desfazer |
| Salvar, inclusive pela confirmação de saída do editor | Erro ao salvar |
| Erro inesperado em qualquer opção de menu, formulário ou confirmação | Erro ao executar a opção |
| Fala indisponível na abertura do programa | Erro ao iniciar a fala |
| Arquivo de configurações descartado ou ilegível, na abertura (DT12) | Erro ao carregar as configurações |
| Falha ao gravar o arquivo de configurações (DT12) | Erro ao salvar as configurações |
| Tocar sem conseguir abrir nenhuma saída de som (DT10) | Erro ao tocar arquivo |

**Redação das mensagens (BUG04, etapa 4):** as regras abaixo valem para todas as mensagens e para as que forem criadas depois.

1. O título diz a operação ("Erro ao salvar"). O texto **não repete** o título: em vez de "Não foi possível tocar o arquivo", "O som não pôde ser iniciado".
2. O texto traz o **motivo** e, sempre que houver algo a fazer, **o que fazer**, nessa ordem e em frases completas: "Não há um ponto memorizado. No player, pressione M para memorizar um ponto."
3. A orientação indica o caminho exato no programa quando existe um: tecla, tela, guia e campo ("em Configurações, guia Desempenho").
4. Sem termos técnicos nem códigos de erro na tela. Os detalhes técnicos vão só para o log (DT11). A exceção é o comando de instalação na versão DEV, enquanto o programa roda pelo código-fonte.
5. Termos padrão: "saída de som" (não "saída de áudio") e "Reproduzindo"/"Pausado", tanto na fala quanto na tela.
6. Proteções internas, que não deveriam acontecer, mostram uma mensagem genérica sem detalhes: "Não foi possível concluir a edição por um erro interno. Tente novamente."
7. Erros inesperados em opções de menu: "Ocorreu um erro inesperado na opção *X*. Tente novamente."

**Mensagens de erro:**

| Operação | Situação | Texto |
|---|---|---|
| Remover | Cursor no início (Antes do cursor) | Não há trecho antes do cursor, porque ele está no início do áudio. No player, posicione o cursor depois do trecho que deseja remover. |
| Remover | Cursor no final (Depois do cursor) | Não há trecho depois do cursor, porque ele está no final do áudio. No player, posicione o cursor antes do trecho que deseja remover. |
| Remover | O áudio ficaria vazio | A remoção deixaria o áudio vazio. Escolha um trecho menor. |
| Remover | Sem ponto memorizado | Não há um ponto memorizado. No player, pressione M para memorizar um ponto. |
| Remover | Cursor no ponto memorizado | O cursor está no ponto memorizado, então não há trecho entre os dois. No player, mova o cursor ou memorize outro ponto. |
| Adição de áudio e Fundo sonoro | Arquivo sem áudio | O arquivo escolhido não tem áudio. Escolha outro arquivo. |
| Fundo sonoro | Cursor no final | O cursor está no final do áudio, então não há onde colocar o fundo sonoro. Escolha "No início" ou mova o cursor no player. |
| Edição | Resultado acima do limite de memória | O resultado ficaria grande demais para o limite de memória. Aumente o valor de Memória em megabytes, em Configurações, guia Desempenho. |
| Edição | Proteção interna (cursor ou volume inválido) | Não foi possível concluir a edição por um erro interno. Tente novamente. |
| Desfazer | Sem alterações | Não há alterações para desfazer. |
| Abrir, Adição de áudio e Fundo sonoro | Extensão não aceita | O formato do arquivo não é aceito. Use arquivos MP3, M4A, WAV ou OGG. |
| Abrir, Adição de áudio e Fundo sonoro | Arquivo inexistente | O arquivo não foi encontrado. Ele pode ter sido movido, renomeado ou apagado. |
| Abrir, Adição de áudio e Fundo sonoro | Arquivo vazio, corrompido ou ilegível | O arquivo está corrompido ou não é um áudio válido. |
| Abrir, Adição de áudio e Fundo sonoro | Arquivo bloqueado ou sem permissão (P1) | O arquivo está em uso por outro programa ou sem permissão de leitura. Feche o programa que está usando o arquivo e tente novamente. |
| Abrir, Adição de áudio e Fundo sonoro | Conteúdo diferente da extensão | O conteúdo do arquivo não corresponde à extensão. Ele pode ter sido renomeado com outra extensão. |
| Abrir, Adição de áudio e Fundo sonoro | Sem faixa de áudio | O arquivo não contém áudio. |
| Abrir, Adição de áudio e Fundo sonoro | Acima do limite de memória | O arquivo é grande demais para o limite de memória configurado. Aumente o valor de Memória em megabytes, em Configurações, guia Desempenho. |
| Abrir, Adição de áudio e Fundo sonoro | Leitura passou de 60 s | A leitura do arquivo demorou demais e foi cancelada. O arquivo pode estar danificado. |
| Abrir, Adição de áudio e Fundo sonoro | PyAV indisponível | A leitura de arquivos de áudio não está disponível. Instale as dependências com: python -m pip install -r requirements.txt |
| Abrir arquivo | Nenhuma saída de som (DT10) | Nenhuma saída de som disponível. Conecte ou ative um dispositivo de som e tente novamente. |
| Tocar arquivo | O som não inicia (P3, DT10) | O som não pôde ser iniciado. Verifique se o dispositivo de som está conectado e ativado. |
| Salvar | Formato configurado inválido | O formato de gravação configurado não é válido. Escolha um formato em Configurações, guia Geral. |
| Salvar | Extensão diferente do formato | O arquivo será salvo no formato *MP3*, definido nas configurações. Use a extensão *.mp3*. |
| Salvar | Sem áudio | Não há áudio para salvar. |
| Carregar as configurações | Arquivo danificado ou alterado fora do programa (DT12) | As configurações estavam danificadas ou foram alteradas fora do Sound Mine. Os valores padrão foram restaurados. Revise as opções em Configurações. |
| Carregar as configurações | Arquivo sem permissão de leitura ou em uso (DT12) | O arquivo de configurações está em uso por outro programa ou sem permissão de leitura. Os valores padrão serão usados até o programa ser fechado. Feche o programa que está usando o arquivo settings.dat e abra o Sound Mine novamente. |
| Salvar as configurações | Falha ao gravar o arquivo (DT12) | As configurações foram aplicadas, mas não puderam ser guardadas. Elas voltarão ao padrão quando o programa for fechado. Verifique se há espaço livre no disco. |
| Salvar | Pasta inexistente | A pasta escolhida não existe. Escolha outra pasta. |
| Salvar | Sem permissão ou arquivo em uso (P2) | Sem permissão para gravar nessa pasta, ou o arquivo está em uso. Escolha outra pasta, como Documentos, ou feche o programa que está usando o arquivo. |
| Salvar | Outras falhas, como disco cheio | Não foi possível salvar o arquivo. Verifique se há espaço livre no disco ou escolha outra pasta. |
| Qualquer opção | Erro inesperado | Ocorreu um erro inesperado na opção *X*. Tente novamente. |
| Abertura do programa | Fala indisponível | A fala pelo leitor de tela não está disponível. Instale as dependências com: python -m pip install -r requirements.txt |

O comando de instalação nas duas últimas mensagens de dependências faz sentido enquanto o programa roda pelo código-fonte (versão DEV) e deve ser revisto na distribuição.

## DT06 — Dependências

| Dependência | Versão | Uso |
|---|---|---|
| wxPython | 4.3.2 | Interface gráfica |
| accessible_output2 | 0.17 | Fala pelo leitor de tela |
| soundfile | 0.13.1 (libsndfile 1.2.2) | Leitura dos sons da interface |
| sounddevice | 0.5.2 (PortAudio V19.7) | Saída de áudio (sons da interface e player) |
| av (PyAV) | 19.0.2 (FFmpeg 9.0.2) | Leitura dos arquivos de áudio no player, em todos os formatos previstos |

O numpy é instalado junto com a soundfile e é usado para guardar as amostras de áudio.

A troca de dispositivo (DT10) usa funções internas da sounddevice (`_terminate`, `_initialize`, `_libname` e `_ffi`). Antes de atualizar a sounddevice, é preciso conferir se elas continuam existindo.

Instalação: `python -m pip install -r requirements.txt`

## DT07 — Editor

O editor (RN02, RN02.1 a RN02.4 e RN03) foi desenvolvido primeiro como um protótipo isolado e, depois de validado, integrado ao menu principal.

**Integração ao menu principal:**

- A opção **Abrir arquivo** abre o Explorador de Arquivos do Windows (`src/view/file_dialog.py`), filtrado para MP3, M4A, WAV e OGG (RN01).
- O arquivo escolhido é carregado pelo `AudioPlayer` (DT08). Se for inválido, o programa mostra o erro e continua no menu principal. Se for válido, abre o menu de edição (`open_editor`, em `editor_menu.py`).
- Cancelar o Explorador volta ao menu principal sem mensagem.
- Esc no menu de edição volta ao menu principal. Ao fechar o editor, a saída de áudio do player é fechada.

**Protótipos (histórico):** durante o desenvolvimento, o editor e o player foram testados separadamente por `editor_prototype.py` e `player_prototype.py`, na raiz. Os arquivos do editor já ficavam nas pastas definitivas, então a integração só trocou a ação de Abrir arquivo em `main_menu.py`. Depois da integração, os protótipos foram removidos. O editor é testado pelo programa normal (`python sound_mine.py`) com os arquivos de `tests\audios`.

- Remover, Misturar e Desfazer alteram o áudio na memória (ver **Operações de edição**).

**Arquivos:**

| Arquivo | Responsabilidade |
|---|---|
| `src/controllers/editor_menu.py` | Menu de edição e submenus |
| `src/models/audio_edit.py` | Operações de edição sobre as amostras (sem interface, testadas em `tests/test_audio_edit.py`) |
| `src/models/audio_player.py` | Player real (DT08) |
| `src/view/editor_screen.py` | Tela do menu de edição |
| `src/view/player_screen.py` | Tela do player |

**Menus:** todos os menus do editor usam `LetterMode.ACTIVATE` e `has_help=True`, e exibem a opção com a letra (DT04).

| Menu | Opções |
|---|---|
| Menu de edição | T - Tocar arquivo, E - Efeitos, R - Remover, M - Misturar, D - Desfazer, S - Salvar |
| Efeitos (título "Qual efeito") | A - Aumentar o volume, D - Diminuir o volume, I - Fade in, O - Fade out, E - Eco, S - Super eco, R - Reverberação, X - Super reverberação. Regras em `docs/regras_negocio_efeitos.md`. Um efeito futuro que ainda não esteja implementado aparece no menu e fala "O efeito *nome* ainda não está disponível."; hoje, os oito efeitos estão implementados. |
| Opções do efeito, na prévia | Aplicar efeito, Não aplicar, Ouvir novamente (confirmação sem cancelamento pelo Esc, ver DT09 e RN09 dos efeitos) |
| Remover | A - Antes do cursor, D - Depois do cursor, E - Entre o cursor e o ponto memorizado |
| Misturar | A - Adição de áudio, F - Fundo sonoro |
| Adição de áudio e Fundo sonoro | I - No início, C - No cursor, F - No final |
| Desfazer alterações | Sim, Não (confirmação sem letras de ativação, ver DT09) |
| Sair do editor | Salvar e sair, Sair sem salvar, Cancelar (ver DT09) |

**Navegação no estilo DOSVOX:**

- Ao abrir, o menu de edição fala apenas "Qual sua opção?". Os submenus falam o título seguido de "Qual sua opção?" (por exemplo, "Remover. Qual sua opção?"), e a confirmação do Desfazer fala a própria pergunta.
- A lista de opções começa fechada: nenhuma opção é exibida nem falada, e Enter não faz nada.
- As letras executam a opção diretamente, com a lista aberta ou fechada, sem falar o nome da opção.
- A lista só é aberta pelas setas: seta para baixo mostra a primeira opção, seta para cima mostra a última. Com a lista aberta, as setas e o Enter funcionam como nos outros menus (DT03).
- Depois de executar uma opção, ou ao voltar de um submenu ou do player, a lista é fechada de novo e a pergunta é falada outra vez.
- A pergunta é falada 150 ms depois (`ANNOUNCE_DELAY_MS`) e sem interromper. Assim, ela não é cortada pelo anúncio do NVDA quando a janela ganha o foco ou uma caixa de diálogo fecha, e vem depois da resposta da opção. Qualquer tecla cancela a pergunta pendente.
- A opção **Desativar dicas do programa** não altera as falas do editor, porque elas não contêm dicas de navegação. As explicações das teclas ficam no F1.
- A janela mostra o arquivo e a posição do cursor (por exemplo, "musica.mp3 - cursor em 0:42 de 3:00"), atualizados depois de cada operação.

- A confirmação do Desfazer segue o padrão da DT09, com as opções **Sim** e **Não**, nessa ordem. Ela abre com **Não** selecionado, para que um Enter acidental não recupere a versão salva.
- Sim exibe a caixa de diálogo de conclusão e volta ao menu de edição. Não volta ao menu de edição e fala "Operação cancelada.".
- Esc volta ao menu anterior. No menu de edição, volta ao menu principal.
- **Confirmação de saída (BUG05):** se houver alterações não salvas, o Esc no menu de edição e o Alt+F4 abrem a mesma confirmação **Sair do editor**: "Sair do editor. Há alterações não salvas. O que deseja fazer?". Ela segue o padrão da DT09 e tem três opções, nesta ordem:
  - **Salvar e sair** (selecionada ao abrir): abre a janela de salvar. Só sai depois de salvar com sucesso. Se a janela for cancelada ou a gravação falhar, volta ao editor, mantém as alterações e fala "O arquivo não foi salvo. O editor continua aberto.".
  - **Sair sem salvar:** descarta as alterações e sai.
  - **Cancelar:** volta ao editor e fala "Operação cancelada.". O Esc na confirmação faz o mesmo.
- Sair, pelo Esc, volta ao menu principal; pelo Alt+F4, fecha o programa. A confirmação e o editor são fechados de uma vez (`ScreenManager.pop_through`), sem reativar o editor no caminho.
- Sem alterações (ou logo depois de salvar), o Esc e o Alt+F4 saem direto, sem perguntar.
- Ao abrir a confirmação, a reprodução é pausada. Se o Alt+F4 for usado com o player aberto e a saída for cancelada, o player volta a tocar, como acontece sempre que ele é reaberto.
- **Uma regra só para os dois caminhos:** a decisão fica em `EditorExit` (`src/controllers/editor_exit.py`), que recebe o destino da saída. O Esc chama `EditorExit.request` pelo `on_back` do editor. O Alt+F4 chega pelo `EVT_CLOSE`: o `ScreenManager` consulta a trava registrada pelo editor (`set_close_guard`) e, se ela pedir confirmação, veta o fechamento (`event.Veto()`). O `ScreenManager` não conhece o player. A trava é retirada quando o editor é destruído. Se o Alt+F4 for usado com a confirmação já aberta, a pergunta é repetida, sem abrir outra confirmação, e o destino passa a ser fechar o programa.
- **Limitação:** quando o Windows está sendo desligado ou a sessão está sendo encerrada, o fechamento pode não ser vetável (`CanVeto()` falso). Nesse caso, o programa fecha sem perguntar.

**Player:** a opção T - Tocar arquivo abre a tela do player e começa a tocar. Enquanto o player está aberto, o menu de edição fica bloqueado: as letras, o Enter e as setas para cima e para baixo não fazem nada.

| Tecla | Comportamento |
|---|---|
| Espaço | Toca ou pausa. Ao pausar, fala "Pausado". No fim do som, recomeça do início. |
| Seta para a esquerda | Volta 5 segundos (`SEEK_SECONDS`). Ao chegar ao começo, fala "Início do som". |
| Seta para a direita | Avança 5 segundos. Ao chegar ao fim, pausa e fala "Fim do som". |
| Home | Vai para o começo e fala "Início do som". |
| End | Vai para o fim, pausa e fala "Fim do som". |
| F1 | Ajuda com as teclas do player. |
| F2 | Fala o tempo percorrido e a duração total (por exemplo, "42 segundos de 3 minutos"). |
| F3 e F4 | Diminuem e aumentam o volume de 10 em 10, entre 0% e 100%, e falam o valor. O volume inicial é 100%. |
| M | Memoriza a posição atual e fala "Ponto memorizado em ...". Usado em Remover entre o cursor e o ponto memorizado. |
| Esc | Pausa e volta ao menu de edição. A posição em que o som parou é o cursor usado pelas operações de edição. |

- Quando o som termina sozinho, o programa fala "Fim do som" e o player continua aberto.
- Ao começar a tocar, o programa não fala nada, porque o próprio som é o retorno.
- A janela mostra o estado do player (arquivo, tocando ou pausado, tempo, volume) e a lista das teclas. O estado é verificado a cada 100 ms (`REFRESH_MS`), e o texto só muda quando o valor muda.

**Decisões provisórias:** os pontos abaixo não estão definidos nas regras de negócio e devem ser revistos antes da integração.

- As letras das opções, exceto o T de Tocar arquivo.
- Qual tecla, F3 ou F4, diminui o volume, o passo e os limites.
- Fundo sonoro: o volume do áudio original vale só no trecho em que o fundo toca, os volumes padrão são 100% e 30%, e "No final" faz o fundo terminar junto com o áudio.

**Operações de edição:**

- A edição acontece nas amostras que o player guarda na memória. O arquivo original nunca é alterado.
- Remover antes do cursor apaga do início até o cursor, e o cursor vai para o início. Remover depois do cursor apaga do cursor até o fim. Remover entre o cursor e o ponto memorizado apaga o trecho entre os dois pontos, em qualquer ordem, e o cursor fica no começo do trecho apagado.
- Toda operação apaga o ponto memorizado, porque a posição dele deixa de corresponder ao mesmo trecho do som.
- Uma operação que deixaria o áudio vazio é recusada.
- Desfazer volta à última versão salva. Enquanto não existe a opção Salvar, essa versão é o áudio como foi aberto. Sem alterações, o programa informa "não há alterações para desfazer" e não abre a confirmação.
- A versão salva é guardada como referência às amostras originais. As remoções não ocupam memória extra.
- Ao concluir, o programa exibe a caixa de diálogo de conclusão (DT05), por exemplo "Trecho anterior removido.".

**Misturar (etapa 2):**

- As duas opções abrem o Explorador de Arquivos (`choose_audio_file`). O arquivo escolhido passa pelas mesmas validações da abertura (DT08) e é convertido para a mesma taxa de amostragem do áudio editado. Cancelar o Explorador não faz nada.
- **Adição de áudio:** insere o arquivo no início, no cursor ou no final. O cursor fica no começo do trecho inserido.
- **Fundo sonoro:** depois de escolher o arquivo, abre o formulário **Fundo sonoro no início/no cursor/no final** (`background_form.py`), com Tab e Shift+Tab, sem navegação circular:
  1. Volume do áudio original: controle deslizante, 0 a 100%, padrão 100%.
  2. Volume da música de fundo: controle deslizante, 0 a 100%, padrão 30%.
  3. Adicionar fundo sonoro: aplica a mistura, mostra a caixa de conclusão e volta ao submenu.
  4. Cancelar (ou Esc): volta ao submenu sem alterar o áudio.
- Os controles deslizantes funcionam como nas configurações: setas de 5 em 5, Page Up e Page Down de 10 em 10, Home e End nos limites.
- Posição do fundo: No início começa em 0, No cursor começa no cursor, e No final termina junto com o fim do áudio (ou começa em 0, se o fundo for mais longo).
- O fundo nunca aumenta a duração: o que passa do fim do áudio é cortado. O volume do áudio original vale só no trecho em que o fundo toca.
- A soma dos dois sons é limitada à faixa válida (-1 a 1), para não estourar.
- O resultado precisa caber no limite de memória (DT08), contando também a versão salva usada pelo Desfazer.

**Salvar (etapa 3):**

- A opção S - Salvar abre a janela "Salvar arquivo de áudio" do Windows, na pasta do arquivo aberto, propondo o nome `<nome>_editado.<formato>`. Se o nome já termina em `_editado`, propõe o mesmo nome.
- O formato, o tipo de canal e a taxa de amostragem vêm das **Configurações** (guia Geral). A janela só mostra arquivos do formato configurado. Uma extensão diferente é recusada, com a explicação de qual extensão usar.
- Gravar por cima de um arquivo que já existe, inclusive o original, exige a confirmação do próprio Windows (`FD_OVERWRITE_PROMPT`).
- A gravação é feita em um arquivo temporário na mesma pasta e só depois substitui o destino (`os.replace`). Se algo falhar, o temporário é apagado e o arquivo de destino fica como estava.
- Antes de gravar, o programa fala "Salvando o arquivo.". Ao terminar, mostra a caixa de conclusão "Arquivo salvo: nome." (DT05).
- Depois de salvar, o editor passa a mostrar o nome do arquivo salvo, e o Desfazer volta a essa versão (RN02.4).
- Cancelar a janela não faz nada.

| Formato | Gravação | Taxas |
|---|---|---|
| MP3 | PyAV (`libmp3lame`), 192 kbps | 44100 e 48000. Com 96000 configurado, grava em 48000 e avisa na mensagem de conclusão. |
| M4A | PyAV (`aac`, contêiner `ipod`), 192 kbps | 44100, 48000 e 96000 |
| WAV | soundfile, PCM 16 bits | 44100, 48000 e 96000 |
| OGG | soundfile, Vorbis, gravado em blocos de 1 segundo | 44100, 48000 e 96000 |

- O OGG usa a soundfile porque o FFmpeg do pacote só tem o codificador Vorbis experimental. A gravação em blocos evita o estouro de pilha da libsndfile ao gravar Vorbis longo de uma vez (DT08).
- A conversão de taxa e de canais é feita pelo PyAV (`AudioResampler`). Mono é a mistura dos dois canais.

**Erros de operação:** quando uma operação não pode ser realizada (cursor no início ou no final, falta de ponto memorizado), o programa exibe uma caixa de diálogo de erro com o título da operação, por exemplo "Erro ao remover trecho". O texto diz o motivo e o que fazer, por exemplo "Não há um ponto memorizado. No player, pressione M para memorizar um ponto." A lista completa está na DT05.

**Alteração em `keys.py`:** foram acrescentados os comandos `TIME` (F2), `VOLUME_DOWN` (F3) e `VOLUME_UP` (F4). Nas telas que não os utilizam, a tecla segue sem efeito.

## DT08 — Player de áudio

O player usa o **PyAV** (FFmpeg) para ler o arquivo e a **sounddevice** para tocar.

**Histórico:** a primeira versão lia com a soundfile, que não lê M4A. A soundfile foi trocada pelo PyAV para atender todos os formatos previstos. Os sons da interface continuam com a soundfile, para não alterar uma funcionalidade já validada.

**Motivo da escolha:**

- O FFmpeg lê todos os formatos previstos e é instalado pelo pip, sem programas externos.
- O arquivo inteiro é decodificado para a memória como amostras (`numpy`, float32, na taxa da placa de som). Ir para o começo, para o fim ou avançar 5 segundos é só mudar a posição, com precisão, em qualquer formato.
- Arquivos mono ficam com um canal na memória, metade do espaço de um estéreo. A decodificação continua passando pela mesma conversão para estéreo do PyAV, que coloca o mono nos dois canais com −3 dB e com os dois canais iguais, e guarda só um deles. As amostras são as mesmas de antes. Na reprodução e no salvamento, o canal é duplicado por blocos, e o resultado é o mesmo estéreo de antes. Eco, fades e volume mantêm o mono. A reverberação devolve estéreo, porque usa respostas diferentes para cada lado. Inserir ou misturar um arquivo estéreo num mono, ou o contrário, produz estéreo, duplicando o lado mono.
- As mesmas amostras servirão às operações de edição (remover e misturar).
- O FFmpeg do pacote também grava AAC (M4A) e MP3, usados pelo Salvar (DT07).
- A saída de áudio é controlada pelo coordenador de saídas (DT10): WASAPI na taxa da própria placa de som, com DirectSound e a saída padrão do Windows como alternativas. O PyAV converte o arquivo para essa taxa ao carregar. A primeira versão deixava a conversão para o WASAPI (`auto_convert`), e o som não saía no headset de teste (48000 Hz) com arquivos de 44100 Hz.

**Alternativas avaliadas e descartadas:** soundfile (não lê M4A e trava ao gravar OGG Vorbis longo de uma vez, com estouro de pilha), python-vlc e python-mpv (exigem programas ou DLLs externos e não entregam as amostras para a edição), FFmpeg executável (exige distribuir o `ffmpeg.exe` e controlar um processo externo), Media Foundation do Windows (não lê OGG sem extensões da loja), pygame, pyminiaudio, pydub, simpleaudio e playsound.

**Formatos aceitos:** `.mp3`, `.m4a` (AAC), `.wav` e `.ogg` (Vorbis e Opus). Outros formatos que o FFmpeg lê, como FLAC, continuam recusados até serem incluídos nas regras de negócio.

**Segurança e validação (`load_audio`):**

- O arquivo é tratado como não confiável.
- Só são aceitas as quatro extensões previstas. Arquivos inexistentes ou vazios são recusados antes de chegar ao FFmpeg.
- O formato real, identificado pelo FFmpeg, precisa corresponder à extensão. Um WAV renomeado para `.ogg` ou um M4A renomeado para `.mp3`, por exemplo, são recusados.
- Só a primeira faixa de áudio é decodificada. Capas e vídeo são ignorados, e um arquivo sem áudio é recusado.
- Limite de memória: a duração declarada é conferida antes de decodificar, e o tamanho real é conferido durante a decodificação, caso a duração declarada seja falsa. O limite é o campo **Memória em megabytes** das configurações. Em Automático (0), é 1024 MB (`DEFAULT_MEMORY_MB`).
- Limite de tempo: a decodificação é cancelada depois de 60 segundos (`DECODE_TIME_LIMIT_SECONDS`), para que um arquivo malformado não trave o programa.
- Qualquer erro do FFmpeg vira a mensagem "O arquivo está corrompido ou não é um áudio válido.", sem fechar o programa.
- A reprodução roda em uma thread de áudio que só copia amostras já carregadas, protegida por trava. Ela não lê arquivos nem chama a interface.

**Riscos:**

- O FFmpeg lê muitos formatos e tem falhas de segurança publicadas com frequência. O PyAV deve ser mantido atualizado, porque cada versão traz um FFmpeg recente. A versão fica fixada no `requirements.txt`.
- Licença: o PyAV é BSD-3. O FFmpeg do pacote se declara "LGPL version 3 or later" e foi compilado com `--enable-version3`, sem `--enable-gpl`. Mesmo assim, ele foi compilado com `--enable-libx264` e `--enable-libx265` e o pacote traz essas DLLs, que são GPL e servem só para vídeo. Essa combinação é contraditória. **Resolvido:** o Sound Mine adotou a GPL-3.0-or-later (arquivo `LICENSE`), compatível com as DLLs GPL do pacote. Ao distribuir um executável, os avisos de licença do FFmpeg e das bibliotecas incluídas, e a indicação de onde obter o código-fonte, precisam acompanhar o programa.
- O pacote ocupa dezenas de MB, por causa do FFmpeg.

**Buffers de reprodução e gravação:** as opções **Buffers para tocar** e **Buffers para gravar** foram retiradas da guia Desempenho. Elas eram guardadas, mas nenhum código as lia:

- A saída de áudio usa `latency="low"` fixo, sem `blocksize`, e o tamanho do buffer fica a cargo da PortAudio (DT10).
- O Sound Mine não terá gravação de áudio, e não existe captura no programa.
- O Salvar não dependia delas. O OGG é gravado em blocos fixos de 1 segundo.

Assim, elas também não participam da persistência das configurações. Uma configuração de latência, se for necessária no futuro, exige regra de negócio própria e testes com o NVDA.

**Player simulado:** o `PlayerState`, usado no início do desenvolvimento do editor, foi retirado. Hoje só existe o `AudioPlayer`.

**Arquivos de teste:** `python tests\gerar_audios.py` cria em `tests\audios` um arquivo de 30 segundos para cada formato aceito e arquivos inválidos para testar as recusas. O tom fica mais agudo do começo para o fim, e há um bipe a cada 5 segundos.

## DT09 — Confirmações

Padrão de todas as confirmações do programa (BUG05). Novas confirmações devem segui-lo.

- Uma confirmação é uma tela própria (`ConfirmScreen`, em `src/view/confirm_screen.py`), montada a partir do modelo `Confirmation` (`src/controllers/confirmation.py`). Ela não é um menu do editor e não usa `MenuItem`.
- As opções são escritas por extenso, sem letra na frente: "Sim", não "S - Sim". Perguntas de sim ou não usam `yes_no`, que monta **Sim** e **Não**, nessa ordem. Confirmações com outras respostas listam as próprias opções (por exemplo, a saída do editor, DT07).
- Ao abrir, o programa fala a pergunta e depois a opção selecionada, sem interromper a pergunta. A tela mostra a pergunta e a opção atual com a posição (por exemplo, "Sim (1 de 2)"). A opção selecionada ao abrir é a mais segura para o caso (`initial_index`).
- Teclas:
  - Setas para cima e para baixo: navegam entre as opções, com o som de navegação. Não há navegação circular; nas pontas, toca o som de borda.
  - Letras: apenas selecionam a opção que começa com a letra e falam a opção. **Nunca executam a ação.** Repetir a letra passa para a próxima opção com a mesma inicial (por exemplo, S alterna entre "Salvar e sair" e "Sair sem salvar"). Letras sem opção correspondente não fazem nada.
  - Enter: executa a opção selecionada. É a única forma de responder.
  - Esc: cancela (`on_cancel`) e volta à tela anterior. **Exceção:** quando a confirmação é criada com `escape_cancels=False`, o Esc não tem efeito, e a ajuda (F1) não cita o Esc. Hoje, só as opções do efeito da prévia (Aplicar efeito, Não aplicar e Ouvir novamente) usam essa exceção, porque nelas o Esc é a passagem da reprodução para as opções e a decisão é sempre pelo Enter (RN09 de `docs/regras_negocio_efeitos.md`).
  - F1: ajuda com a pergunta, as opções e as teclas.
- Um segundo Enter enquanto a resposta está sendo processada é ignorado. Se a ação falhar com um erro inesperado, o programa mostra a mensagem de erro e a confirmação continua respondendo.
- A confirmação de sobrescrita ao salvar é a caixa nativa do Windows (DT07) e não segue este padrão. A troca dela por uma `ConfirmScreen` fica pendente.

## DT10 — Saída de áudio e troca de dispositivo

Correção do P3 do BUG04 (falha silenciosa ao tocar), junto com a troca automática de dispositivo de som. Código em `src/models/audio_output.py`.

**Comportamento comprovado** (diagnóstico de 13/11/2026, com o headset desconectado e reconectado, e observação do NVDA):

- Ao desconectar, o stream WASAPI **para sozinho**. No mesmo instante, o aviso de estado do WASAPI informa erro com o código `0x88890004` (`AUDCLNT_E_DEVICE_INVALIDATED`), o `finished_callback` é chamado e `active` passa a falso.
- O PortAudio lê a lista de dispositivos só ao iniciar. `PaWasapi_UpdateDeviceList` **não funciona** na compilação do PortAudio da sounddevice 0.5.2: retorna `paInternalError` (-9986). A única forma de atualizar a lista é reiniciar o PortAudio (`sounddevice._terminate()` e `_initialize()`). Isso leva cerca de 20 ms e fecha **todas** as saídas abertas.
- Os índices dos dispositivos mudam depois de reiniciar. Por isso, o dispositivo é identificado pelo **nome completo** no WASAPI.
- A consulta às saídas do Windows (`winmm`) mostra na hora a remoção, a reconexão e a mudança do dispositivo padrão. Os nomes vêm cortados em 31 caracteres e são comparados como prefixo.
- O NVDA segue o dispositivo padrão do Windows e passa a falar no novo dispositivo imediatamente.

**Arquitetura:**

- `OutputCoordinator` é o único dono das saídas de áudio. O player e os sons da interface se registram nele e só informam a taxa de que precisam (`prepare_output`) e o callback (`audio_callback`). Eles não abrem nem fecham streams.
- `PortAudioBackend` isola o acesso ao PortAudio e ao Windows, para os testes usarem um substituto.
- Cada saída aberta (`PortAudioOutput`) registra o aviso de estado do WASAPI e o `finished_callback`. O aviso usa `PaWasapi_SetStreamStateHandler`, chamado por `ctypes`, porque a sounddevice não o expõe. Esses avisos chegam por threads do PortAudio e **só marcam um sinal** (`threading.Event`). Toda reação acontece na thread do wx.
- O `ScreenManager` verifica as saídas a cada 500 ms (`OUTPUT_CHECK_MS`), com um timer do wx. Ao fechar o programa, o timer para antes de as saídas serem liberadas.

**Detecção:**

- Desconexão: aviso de erro do WASAPI, `finished_callback` ou `active` falso. Nas saídas DirectSound e MME, que não têm o aviso do WASAPI, também a parada do callback por duas verificações seguidas.
- Reconexão e troca do padrão: comparação da lista de saídas do Windows entre duas verificações.

**Regras de troca:**

| Situação | Ação |
|---|---|
| Falha da saída atual | Troca imediata para o preferencial, se estiver disponível, ou para o padrão atual do Windows. O preferencial não muda. |
| O padrão do Windows muda, o padrão anterior continua conectado e o novo já estava conectado (troca deliberada) | O novo padrão vira o preferencial, e o programa troca para ele. |
| O preferencial reaparece | Volta a ele depois de 2 s estável (`STABLE_SECONDS`), com no mínimo 5 s desde a última troca (`MIN_SWITCH_SECONDS`). |
| Nenhuma saída disponível | Novas tentativas com espera crescente: 2, 4, 8, 16 e 30 s (`RETRY_SECONDS`). |

- O preferencial é o padrão do WASAPI ao abrir o programa. Ele só muda com uma troca deliberada do padrão no Windows.
- Cada troca fecha as saídas do player e dos sons da interface, reinicia o PortAudio e reabre as duas no destino.

**Estado do player:** a posição e a intenção de tocar ficam no `AudioPlayer`, e não no stream. A troca não chama `play()` nem `pause()`: tocando continua tocando da mesma posição, e pausado continua pausado. Sem nenhuma saída, a intenção e a posição ficam guardadas, e o player volta exatamente a esse estado quando uma saída aparecer. Só se perde o áudio que já estava no buffer do dispositivo no momento da desconexão.

**Taxa de amostragem:**

- O player continua na taxa em que o arquivo foi carregado. Se o novo dispositivo tiver a mesma taxa, a saída é WASAPI. Se a taxa for diferente, o player abre pelo DirectSound nessa taxa, e o Windows faz a conversão. O áudio e as edições em memória não são tocados.
- Os sons da interface são recarregados na taxa do novo dispositivo.
- A conversão automática do WASAPI (`auto_convert`) continua descartada (DT08).
- Na máquina de teste, todas as saídas WASAPI usam 48000 Hz.

**P3:** ao tocar (Espaço ou entrada no player), o programa confere a saída e, se ela tiver parado, tenta recuperar na hora.

- Recuperou: toca normalmente.
- Não há nenhum dispositivo: a intenção de tocar fica guardada, a tela mostra "Aguardando saída de som" e o Espaço fala "Reproduzindo. Aguardando saída de som".
- Há dispositivos, mas nenhuma saída abre: caixa "Erro ao tocar arquivo" com "O som não pôde ser iniciado. Verifique se o dispositivo de som está conectado e ativado." (`PlaybackError`), e o player fica pausado.
- O programa nunca fala "Reproduzindo" sem som e sem avisar.

**Mensagens:** faladas sem interromper, 300 ms depois da troca (`OUTPUT_ANNOUNCE_MS`), e escritas na linha de estado do editor e do player. Os eventos automáticos não abrem caixa de diálogo.

| Evento | Mensagem |
|---|---|
| Troca por desconexão, troca deliberada ou saída recuperada | Saída de som: *nome do dispositivo*. |
| Volta ao preferencial | Saída de som de volta: *nome*. |
| Nenhuma saída | Nenhuma saída de som disponível. |

O nome do dispositivo é falado ao usuário, mas não é gravado no log.

**Riscos e limitações:**

- Usa funções internas da sounddevice (`_terminate`, `_initialize`, `_libname` e `_ffi`) e uma função do PortAudio por `ctypes`. Por isso a versão da sounddevice fica fixada (DT06). Tudo fica dentro de `try`: se falhar, a saída fica indisponível e o programa avisa, sem fechar.
- A volta ao preferencial corta as saídas por cerca de 40 ms, uma vez por volta.
- Dois aparelhos com o mesmo nome não podem ser diferenciados.
- O caminho pelo DirectSound (taxa diferente) e os aparelhos Bluetooth não foram testados com hardware real.
- Abrir um arquivo sem nenhuma saída disponível continua mostrando "Erro ao abrir arquivo".

## DT11 — Registro de erros

Etapa 3 do BUG04, seguindo a seção 6 do relatório técnico da etapa 1. Código em `src/models/app_log.py`, configurado por `setup_logging` no início de `main.py`.

**Local e tamanho:**

- O arquivo é `sound_mine.log`, em UTF-8, na pasta `logs` dentro da pasta do Sound Mine (`PROGRAM_LOG_FOLDER`). A pasta `logs/` está no `.gitignore`.
- Se a pasta do programa não aceitar gravação, como numa instalação em `C:\Program Files`, o log vai automaticamente para `%LOCALAPPDATA%\Sound Mine\logs`. Se nenhuma das duas aceitar, os erros ficam só no console, com um único aviso, sem caminho.
- A pasta é escolhida no primeiro registro, criando e apagando um arquivo temporário nela. A permissão do Windows não é confiável numa simples consulta (`os.access`) em pastas protegidas.
- A localização está no `readme.md`.
- **Mudança em relação à seção 6.5 do relatório**, que previa só o `%LOCALAPPDATA%`: a pasta do programa foi escolhida pelo responsável do projeto, pela facilidade de achar o log, mantendo o `%LOCALAPPDATA%` como reserva para a versão instalada. **Risco aceito:** o log acompanha cópias e compactações da pasta do programa. Ele não contém dados pessoais.
- A rotação usa o `RotatingFileHandler` da biblioteca padrão: 1 MB por arquivo e 3 arquivos antigos (cerca de 4 MB no máximo). Não há dependência nova.
- O arquivo só é criado no primeiro registro (`delay=True`). Nada é enviado pela rede.
- O nível continua `WARNING`. Os registros também aparecem no console.

**Conteúdo de cada registro:** data e hora, nível, versão, módulo, função e linha, operação (`operação=salvar`), extensão e tamanho do arquivo de áudio quando houver um envolvido (`arquivo=(.mp3, 4521 bytes)`), a mensagem e o traceback com os caminhos tratados.

- No primeiro registro de cada execução, um cabeçalho informa a versão do Sound Mine, a versão do Windows e do Python, as versões do wxPython, PyAV, sounddevice e soundfile e se o leitor de tela está disponível.
- No salvamento, o arquivo de destino ainda não existe, então só a extensão é registrada.
- Codec, taxa de amostragem, canais, duração, configurações de gravação e limite de memória **não** são registrados nesta etapa.

**Operação e um registro por ocorrência:**

- `operation(nome, arquivo)` é um contexto (`ContextVar`) aberto onde cada operação começa: Abrir arquivo, Remover, Adição de áudio, Fundo sonoro, Desfazer, Salvar e Tocar arquivo. Os menus, formulários e confirmações abrem o contexto "executar a opção", que vale para erros inesperados. Todo registro feito dentro do contexto recebe a operação e os dados do arquivo.
- `Announcer.error` só grava "Erro informado ao usuário: *operação* (*tipos da exceção*, errno)" se **nenhum** registro foi feito na mesma operação. Assim, um erro com registro técnico na origem não é gravado duas vezes, e um erro previsto (por exemplo, "cursor no início do áudio") também fica registrado uma vez. O texto da mensagem mostrada ao usuário não é gravado.

**Privacidade (seção 6.3 e 6.4 do relatório):** um formatador limpa cada registro inteiro antes de gravar, inclusive o traceback.

| Dado | Tratamento |
|---|---|
| Caminhos dos módulos do programa | Relativos, por exemplo `src\models\audio_save.py` |
| Instalação do Python | `<python>` |
| Caminhos entre aspas (mensagens de `OSError` e do PyAV) | `'<arquivo>.<extensão>'` ou `'<caminho>'` |
| Caminhos de áudio fora de aspas | `<arquivo>.<extensão>` |
| Pasta do perfil do usuário | `%USERPROFILE%` |
| Outras pastas `C:\Users\<nome>` | `C:\Users\<usuário>` |

Além disso, os registros que gravavam dados pessoais foram corrigidos na origem:

- a falha de leitura grava o tipo do erro, sem o caminho;
- a falha de salvamento grava o formato, sem o caminho;
- a falha de fala grava só o tipo do erro, sem o texto falado;
- os sons da interface gravam só o nome do som.

Nunca são gravados o nome do usuário ou do computador, nomes de arquivos e pastas pessoais, conteúdo ou metadados dos áudios, textos falados nem o nome do dispositivo de som (DT10).

**Erros não tratados:** `sys.excepthook` (usado pelo wxPython para exceções em eventos) e `threading.excepthook` gravam o erro como `CRITICAL` e depois chamam o tratamento original, sem mudar o comportamento.

**Falhas do próprio log:**

- Se nenhuma pasta puder ser usada, o programa segue só com o console, com um único aviso, sem o caminho.
- `logging.raiseExceptions = False`: uma falha de escrita (disco cheio, permissão, arquivo bloqueado) nunca interrompe a operação do usuário.
- O usuário não recebe mensagem sobre falhas do log.
- Nada é gravado no callback de áudio.

**Limitações:**

- A limpeza por padrão de texto pode não reconhecer um caminho fora de aspas que não termine em extensão de áudio. Os pontos conhecidos foram corrigidos na origem, e os testes cobrem os formatos usados pelo Python e pelo PyAV.
- Duas instâncias do Sound Mine abertas ao mesmo tempo podem disputar a rotação do arquivo. A falha é silenciosa e não afeta o uso.
- O registro "Erro informado ao usuário" só é feito quando a tela informa o erro dentro de uma operação conhecida, ou sem nenhuma operação. Erros mostrados fora desses fluxos continuam sendo registrados, mas com `operação=-`.

## DT12 — Persistência das configurações

**Funcionamento no programa:**

- Ao abrir, `load_startup_settings` (`src/controllers/settings.py`) carrega o arquivo, aplica os valores e liga ou desliga os sons da interface. A leitura acontece depois do aviso de fala indisponível e antes da tela de abertura.
- Arquivo descartado (`TAMPERED`) ou ilegível (`UNREADABLE`) gera o erro "Erro ao carregar as configurações" (DT05). Um valor corrigido (`CORRECTED`) só é registrado no log, sem aviso.
- **Salvar configurações** aplica os valores e grava o arquivo. Se a gravação falhar, os valores continuam valendo até o programa fechar, e aparece o erro "Erro ao salvar as configurações", no lugar de "Configurações salvas.". **Cancelar** não grava nada.
- Leitura e gravação rodam dentro de uma operação do log (DT11), para que o erro não seja registrado duas vezes.
- **Desativar sons da interface** é guardada e aplicada ao abrir, mas os sons de abertura e de fechamento do programa sempre tocam (`ALWAYS_PLAYED`, em `InterfaceSounds`).

**Local:** por enquanto, `settings.dat` na pasta do programa, ao lado de `sound_mine.py` (`SETTINGS_PATH`). O arquivo e a cópia `settings.dat.invalido` ficam fora do git (`.gitignore`). Se a pasta do programa não aceitar gravação, como numa instalação em `C:\Program Files`, as configurações não são guardadas, e o usuário é avisado. Mudar para `%APPDATA%\Sound Mine` fica para quando houver instalador.

**Formato:** o conteúdo é montado em JSON (UTF-8), compactado com `zlib` e gravado em base64 (`encode`). Só usa a biblioteca padrão do Python, sem dependência nova. Aberto no Bloco de Notas, o arquivo mostra só letras e números, sem nenhum valor legível. O conteúdo, antes de compactar, é:

```json
{
  "versao": 1,
  "configuracoes": { "language": "Português", "memory_mb": 0 },
  "verificacao": "<HMAC-SHA256>"
}
```

**Detecção de adulteração:**

- `verificacao` é um HMAC-SHA256 da versão e das configurações, em forma padronizada (chaves em ordem, sem espaços), com uma chave guardada no programa (`SIGNING_KEY`). Recalcular a verificação exige conhecer essa chave.
- Detecta edição manual, edição por outro programa e arquivo danificado. Trocar um único caractere do arquivo já faz a verificação falhar.
- **Limite:** não é criptografia de verdade. A compactação só esconde os valores, e a chave está no código, que qualquer pessoa pode ler. Quem fizer isso consegue decifrar e regravar o arquivo. Sem vínculo com o computador, nenhuma chave pode ficar realmente secreta. A proteção real continua sendo a validação de cada valor, que nunca deixa entrar um valor fora das regras do model.
- Criptografia com AES (biblioteca `cryptography`) foi descartada: acrescentaria uma dependência sem proteger mais, porque a chave também ficaria no código. A DPAPI do Windows foi descartada porque prende o arquivo ao usuário e ao computador.
- **Arquivo antigo:** o `settings.json` legível, usado durante o desenvolvimento, não é convertido. Como o nome mudou, ele é ignorado e pode ser apagado.

**Leitura (`load_settings`):** o arquivo é tratado como não confiável.

| Situação | Resultado | Estado |
|---|---|---|
| Arquivo não existe | Padrões | `NEW` |
| Lido e válido | Valores do arquivo | `LOADED` |
| Verificação confere, mas algum valor está fora das regras, tem tipo errado ou falta | Só esses valores voltam ao padrão | `CORRECTED` |
| Maior que 64 KB, base64 inválido, compactação danificada ou que passa de 64 KB ao descompactar ("bomba zip"), UTF-8 ou JSON inválido, chave repetida, estrutura ou versão diferente, verificação que não confere | Todos os padrões. O arquivo é renomeado para `settings.dat.invalido`. | `TAMPERED` |
| Sem permissão de leitura ou arquivo em uso | Padrões. O arquivo fica como está. | `UNREADABLE` |

- A validação de cada valor (`is_valid` e `settings_from`, em `src/models/settings.py`) usa `OPTIONS`, `RANGES` e os padrões do `Settings`. Números precisam ser inteiros: `true`, `4.5` e `"4"` são recusados. Chaves desconhecidas são ignoradas.
- O log registra só o motivo e os nomes das configurações corrigidas, nunca o caminho nem os valores (DT11).

**Gravação (`save_settings`):** cria a pasta se preciso, grava num arquivo temporário na mesma pasta e só depois substitui o arquivo (`os.replace`). Se falhar, o temporário é apagado, o arquivo anterior fica como estava e é lançado `SettingsSaveError`.
