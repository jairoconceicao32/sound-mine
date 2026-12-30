# Sound Mine — Decisões Técnicas

Este documento registra as decisões técnicas relevantes do Sound Mine e os motivos de cada uma.

---

## DT01 — Estrutura do projeto

- `sound_mine.py` na raiz é o ponto de entrada e apenas chama `src/main.py`.
- Todo o código fica em `src/`:
  - `src/controllers`: modelo e definições dos menus (`menu_model.py`, `menu_navigator.py`, `main_menu.py`, `editor_menu.py`) e o formulário de configurações (`settings.py`).
  - `src/models`: gerenciamento das telas (`screen_manager.py`), os valores das configurações (`settings.py`), o player (`audio_player.py`) e as operações de edição (`audio_edit.py`).
  - `src/view`: telas, exibição, teclado, fala e mensagens.
  - `src/translator`: tradução da interface (DT13).
- Testes em `tests/`, com `unittest` da biblioteca padrão.
- A versão do programa fica na variável global `SOUND_MINE_VER`, no ponto de entrada `sound_mine.py`, e é passada para `main(version)`. Nenhum arquivo de `src/` define a versão. Valor atual: `Sound Mine 0.1.0 DEV`.
- O código não leva comentários nem docstrings.

**Execução:** `python sound_mine.py`
**Editor de traduções:** `python tradutor.py` (DT13)
**Testes:** `python -m unittest`

## DT02 — Sistema próprio de menus

O Sound Mine não utiliza barra de menus, menus suspensos, submenus nem listas nativas do Windows.

**Motivo:** listas e menus nativos fazem o leitor de tela anunciar "lista", "painel" ou o menu do sistema, e podem gerar leituras duplicadas.

**Como funciona:**

- O foco fica em um ponto de foco invisível dentro da janela (`FocusSink`, em `src/view/screen.py`), e não na própria janela. Os painéis não aceitam foco (`NoFocusPanel`).
- Todas as teclas chegam pelo `EVT_CHAR_HOOK` da janela e são traduzidas em comandos em um único lugar (`src/view/keys.py`). Isso garante a mesma navegação em todas as telas.
- O foco é devolvido com `wx.CallAfter` sempre que a janela é exibida ou reativada. Cada tela pode indicar outro destino para o foco (`focus_target`).

**Ponto de foco:** se o foco ficasse na janela, o NVDA falaria o título sempre que o foco voltasse para ela (por exemplo, ao sair de uma caixa de edição). Por isso ele fica no `FocusSink`, que informa um nome e um tipo ao leitor de tela por meio de `wx.Accessible` (`FocusAccessible`). É o que o leitor fala no Insert+Tab:

- nos menus e nas demais telas do programa, o título da janela, com o tipo "aplicativo" (o Narrador recebe "janela");
- nos formulários de configurações, o campo atual e o seu valor, com o tipo "item de lista" (`Screen.focus_text`). Campos com controle nativo são anunciados pelo próprio leitor;
- no editor de traduções, o título na lista principal (idiomas) e o item em foco, com o tipo "item de lista", nas listas de seções e de frases (`ListScreen`).

O nome é lido no momento da consulta. Não se usa `SetLabel` para isso, porque ele dispara o evento de mudança de nome do Windows e o leitor poderia falar o item duas vezes.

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
- Ao sair de um controle nativo para um campo do programa, o foco volta ao `FocusSink`, e o próprio leitor de tela anuncia o campo. O programa não fala nesse caso, para o campo não ser lido duas vezes. Sem leitor de tela ativo (`Speaker.screen_reader_active`), o programa fala o campo pela voz do Windows, 150 ms depois (`ANNOUNCE_DELAY_MS`).
- Os botões passaram a ser nativos porque essa espera causava, na época, um atraso perceptível na leitura ao ir, com Tab, do último campo de uma guia até Salvar. Com o `wx.Button`, o próprio NVDA anuncia o botão ao receber o foco, sem espera.
- Listas e seletor de guias continuam no sistema próprio. O programa fala o campo quando o foco já está no `FocusSink`: ao trocar o valor e ao ir de um desses campos para outro.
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

- Motivo da escolha: suporte a vários leitores de tela e licença MIT.
- Riscos: a biblioteca recebe poucas atualizações e carrega DLLs próprias.
- Proteções: a versão está fixada em `requirements.txt`. Se a fala não iniciar, o programa continua funcionando e avisa o usuário ao abrir.

**Troca de leitor durante o uso:** antes de cada fala, o `Speaker` (`src/view/speaker.py`) pergunta à biblioteca qual é o primeiro leitor ativo e guarda o último que usou. Quando o leitor muda (por exemplo, o NVDA é desligado e a fala passa para a voz do Windows, ou o NVDA é religado), o leitor anterior é calado antes de a nova fala começar.

- Motivo: a biblioteca troca de leitor sozinha, mas não cala o anterior. Ao religar o NVDA, a voz do Windows continuava falando o que estava na fila, e as duas falas se misturavam.
- Se calar o leitor anterior falhar, a nova fala sai mesmo assim e a falha fica no registro de erros.

**Voz do Windows em segundo plano:** a fala pela voz do Windows (SAPI) é feita por uma tarefa própria (`SapiWorker`, em `src/view/speaker.py`), criada só quando essa voz é usada pela primeira vez. O programa entrega o texto e continua respondendo na hora. Os leitores de tela, como o NVDA, continuam falando direto.

- Motivo: interromper a voz do Windows enquanto ela fala trava quem fez o pedido até ela parar. Medido em 2026-12-11, com o NVDA desligado: de 270 a 680 ms a cada fala, sentidos como atraso a cada tecla. O NVDA responde em menos de 1 ms. Interromper e falar numa única chamada não muda esse tempo.
- A voz do Windows só pode ser usada pela tarefa que a criou. Por isso a tarefa cria a própria voz (`pythoncom.CoInitialize` e `SAPI5`), separada da que a biblioteca usa para saber se a voz existe.
- Uma fala que interrompe descarta as falas que ainda estão esperando, e só a mais recente é dita. Falas que não interrompem entram na fila.
- Se a voz não iniciar ou uma fala falhar, a falha vai para o registro de erros e o programa continua. A tarefa fecha junto com o programa.

**Mensagem de abertura:** ao abrir um menu, o programa fala e mostra a mensagem de abertura do menu (`intro`, ou o título quando não houver). Depois de 3 segundos (`MESSAGE_TIME_MS`), o texto sai da janela e o item atual é falado sem interromper a mensagem. Uma seta ou letra interrompe a mensagem imediatamente. Com a opção **Desativar dicas do programa** marcada, a mensagem de abertura é apenas o título do menu, e o `F1` não faz nada: `ScreenManager.show_help` não abre a ajuda. Por isso a linha de teclas das telas de progresso (`SaveScreen`) só acrescenta "F1: ajuda" quando as dicas estão ativadas.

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
| Opção atual, valor do campo, resposta de uma tecla ("Pausado", "Reproduzindo", "Volume 50%", "Início do som", "Início da seleção em…") | Menus, configurações e player | Sim, porque é a resposta direta à tecla. |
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
2. O texto traz o **motivo** e, sempre que houver algo a fazer, **o que fazer**, nessa ordem e em frases completas: "Não há trecho selecionado. No player, pressione M no início e depois no fim do trecho."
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
| Remover | Sem seleção | Não há trecho selecionado. No player, pressione M no início e depois no fim do trecho. |
| Remover e efeitos | Seleção incompleta | A seleção está incompleta. No player, marque o fim do trecho com M ou desfaça a seleção pressionando M duas vezes. |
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
| Abrir, Adição de áudio e Fundo sonoro | Leitura passou do limite de tempo (DT08) | A leitura do arquivo demorou demais e foi cancelada. O arquivo pode estar danificado. |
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

Nos erros de memória, a orientação para aumentar o limite vale para a configuração manual. Em Automático, a orientação é: "Feche outros programas para liberar memória e abra o arquivo novamente."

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
| Efeitos (título "Qual efeito") | A - Aumentar o volume, D - Diminuir o volume, I - Fade in, O - Fade out, E - Eco, S - Super eco, R - Reverberação, X - Super reverberação, T - Inverter o áudio, G - Graves, H - Agudos. Cada efeito tem, logo abaixo, um segundo item "*efeito* no trecho selecionado" (por exemplo, "Shift + A - Aumentar o volume no trecho selecionado"), ativado por Enter na lista ou por Shift mais a letra. Ele aplica o efeito somente no trecho selecionado e recusa sem seleção completa (`MenuItem.shift`; `KeyCommand.shift` vem de `ShiftDown()`). Regras em `docs/regras_negocio_efeitos.md` e, para Graves e Agudos, em `docs/regras_negocio_marcacoes_equalizacao.md`. Um efeito futuro que ainda não esteja implementado aparece no menu e fala "O efeito *nome* ainda não está disponível."; hoje, os onze efeitos estão implementados. |
| Opções do efeito, na prévia | Aplicar efeito, Não aplicar, Ouvir novamente (confirmação sem cancelamento pelo Esc, ver DT09 e RN09 dos efeitos) |
| Remover | A - Antes do cursor, D - Depois do cursor, E - Remover a seleção |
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
- A opção **Desativar dicas do programa** não altera as falas do editor, porque elas não contêm dicas de navegação. As explicações das teclas ficam no F1, que essa opção desativa.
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
| M | Marca o início e, no toque seguinte, o fim da seleção, falando a posição. Dois toques com menos de 500 ms (`DOUBLE_PRESS_MS`) desfazem a seleção; a tecla mantida pressionada não conta. O estado da seleção fica em `src/models/selection.py`. Usado pelos efeitos e por Remover a seleção. |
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
- Remover antes do cursor apaga do início até o cursor, e o cursor vai para o início. Remover depois do cursor apaga do cursor até o fim. Remover a seleção apaga o trecho entre o início e o fim marcados, em qualquer ordem, e o cursor fica no começo do trecho apagado.
- Toda operação apaga a seleção, porque as posições dela deixam de corresponder ao mesmo trecho do som.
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
- A mistura roda em segundo plano, na mesma tela dos efeitos (`SaveTask` e `SaveScreen`): Espaço informa o andamento e Esc cancela. `AudioPlayer.prepare_edit` calcula fora da trava do player, para a interface continuar respondendo, e `apply_edit` troca o áudio no final. Ao cancelar, o programa volta ao formulário, com os volumes escolhidos. Remover e Adição de áudio continuam imediatos, com `edit`.
- O resultado precisa caber no limite de memória (DT08), contando também a versão salva usada pelo Desfazer.
- Com a edição de arquivos grandes desmarcada, o limite é conferido antes do cálculo dos efeitos e do fundo sonoro (`audio_buffer.expect`) e a cada bloco novo (`Allocation`). O que não cabe é recusado sem processar o áudio inteiro.
- Quando falta memória para um efeito novo, o programa descarta a cópia guardada para substituir o efeito anterior, mas só se isso bastar para o efeito caber. A cópia nunca é descartada durante uma substituição, porque é a base do novo efeito.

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

**Erros de operação:** quando uma operação não pode ser realizada (cursor no início ou no final, falta de seleção), o programa exibe uma caixa de diálogo de erro com o título da operação, por exemplo "Erro ao remover trecho". O texto diz o motivo e o que fazer, por exemplo "Não há trecho selecionado. No player, pressione M no início e depois no fim do trecho." A lista completa está na DT05.

**Alteração em `keys.py`:** foram acrescentados os comandos `TIME` (F2), `VOLUME_DOWN` (F3) e `VOLUME_UP` (F4). Nas telas que não os utilizam, a tecla segue sem efeito.

**Registro dos efeitos por trecho:** o `AudioPlayer` guarda um `EffectRegion` (`src/models/effects/regions.py`) para cada efeito com família, com o identificador do efeito, o início e o fim em quadros e uma marca própria. As regras estão na RN14, na RN15 e na RN16 de `docs/regras_negocio_efeitos.md`.

- `effect_conflict` compara o trecho escolhido com os registrados e devolve a situação: livre, repetido, repetido em trechos, repetido na versão salva ou uma das situações de substituição.
- Nas edições, `follow` monta uma faixa de marcação para cada trecho e aplica nela a mesma operação usada nos níveis de volume. Assim, uma edição nova que já ajuste os níveis ajusta também o registro, sem código próprio.
- A marca do trecho é mantida depois das edições. É por ela que o programa sabe se o efeito está na última versão salva e, portanto, não pode ser desfeito.

## DT08 — Player de áudio

O player usa o **PyAV** (FFmpeg) para ler o arquivo e a **sounddevice** para tocar.

**Histórico:** a primeira versão lia com a soundfile, que não lê M4A. A soundfile foi trocada pelo PyAV para atender todos os formatos previstos. Os sons da interface continuam com a soundfile, para não alterar uma funcionalidade já validada.

**Motivo da escolha:**

- O FFmpeg lê todos os formatos previstos e é instalado pelo pip, sem programas externos.
- O arquivo inteiro é decodificado para a memória como amostras (`numpy`, float32, na taxa da placa de som). Ir para o começo, para o fim ou avançar 5 segundos é só mudar a posição, com precisão, em qualquer formato.
- Arquivos mono ficam com um canal na memória, metade do espaço de um estéreo. A decodificação continua passando pela mesma conversão para estéreo do PyAV, que coloca o mono nos dois canais com −3 dB e com os dois canais iguais, e guarda só um deles. As amostras são as mesmas de antes. Na reprodução e no salvamento, o canal é duplicado por blocos, e o resultado é o mesmo estéreo de antes. Eco, fades e volume mantêm o mono. A reverberação devolve estéreo, porque usa respostas diferentes para cada lado. Inserir ou misturar um arquivo estéreo num mono, ou o contrário, produz estéreo, duplicando o lado mono.
- As mesmas amostras servirão às operações de edição (remover e misturar).
- Aumentar e diminuir o volume não copiam o áudio. Cada bloco do `AudioTrack` tem um ganho (`gains`), aplicado na leitura (`read`, `read_into`, `scratch` e `chunks`). Só as transições de 10 ms nas bordas do trecho são gravadas como amostras novas. Quem ler `blocks` diretamente recebe as amostras sem o ganho e precisa aplicá-lo.
- O FFmpeg do pacote também grava AAC (M4A) e MP3, usados pelo Salvar (DT07).
- A saída de áudio é controlada pelo coordenador de saídas (DT10): WASAPI na taxa da própria placa de som, com DirectSound e a saída padrão do Windows como alternativas. O PyAV converte o arquivo para essa taxa ao carregar. A primeira versão deixava a conversão para o WASAPI (`auto_convert`), e o som não saía no headset de teste (48000 Hz) com arquivos de 44100 Hz.

**Alternativas avaliadas e descartadas:** soundfile (não lê M4A e trava ao gravar OGG Vorbis longo de uma vez, com estouro de pilha), python-vlc e python-mpv (exigem programas ou DLLs externos e não entregam as amostras para a edição), FFmpeg executável (exige distribuir o `ffmpeg.exe` e controlar um processo externo), Media Foundation do Windows (não lê OGG sem extensões da loja), pygame, pyminiaudio, pydub, simpleaudio e playsound.

**Formatos aceitos:** `.mp3`, `.m4a` (AAC), `.wav` e `.ogg` (Vorbis e Opus). Outros formatos que o FFmpeg lê, como FLAC, continuam recusados até serem incluídos nas regras de negócio.

**Segurança e validação (`load_audio`):**

- O arquivo é tratado como não confiável.
- Só são aceitas as quatro extensões previstas. Arquivos inexistentes ou vazios são recusados antes de chegar ao FFmpeg.
- O formato real, identificado pelo FFmpeg, precisa corresponder à extensão. Um WAV renomeado para `.ogg` ou um M4A renomeado para `.mp3`, por exemplo, são recusados.
- Só a primeira faixa de áudio é decodificada. Capas e vídeo são ignorados, e um arquivo sem áudio é recusado.
- Limite de memória: a duração declarada, a taxa de amostragem de destino e os canais permitem estimar o tamanho descompactado antes de decodificar. O tamanho real é conferido antes de copiar cada bloco, caso a duração declarada seja falsa. O limite é o campo **Memória em megabytes** das configurações. Um valor positivo continua sendo um limite manual, até 4096 MB.
- Em Automático (0), `src/models/memory_budget.py` consulta `GlobalMemoryStatusEx` do Windows, sem dependências adicionais. O orçamento é metade do menor valor entre a RAM disponível, a capacidade disponível de comprometimento de memória e o espaço de endereçamento disponível. Não há piso nem teto de 1024 MB: pouca memória reduz o orçamento, e máquinas com mais memória podem trabalhar acima do antigo limite. Apenas se a consulta falhar, o limite de reserva é 1024 MB (`DEFAULT_MEMORY_MB`).
- A abertura captura um orçamento antes de decodificar. O editor também captura seu orçamento ao abrir, mantendo-o estável durante edições, efeitos e prévias: a memória consumida pelo próprio áudio não diminui esse orçamento. Arquivos adicionais consultam a disponibilidade atual antes de carregar e o resultado da edição continua sujeito ao orçamento do editor. Essa estimativa não reserva RAM nem limita as alocações temporárias das bibliotecas; outros programas podem consumir memória depois da consulta.
- Limite de tempo: a decodificação é cancelada depois de 1 segundo para cada 10 segundos de áudio, com mínimo de 60 segundos e máximo de 10 minutos (`decode_time_limit`), para que um arquivo malformado não trave o programa e um computador lento consiga abrir arquivos longos. Sem duração declarada, o limite é de 60 segundos.
- Durante a abertura, a reprodução lê direto dos blocos já decodificados (`_Samples.read_into`), com o mesmo custo em qualquer posição e tamanho de arquivo.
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
- No programa empacotado (`sys.frozen`), a pasta do programa é a do `Sound Mine.exe` (`sys.executable`), e não a `_internal`, que é trocada a cada atualização. O log fica em `logs`, ao lado do `Sound Mine.exe`, e a atualização do portable não toca nessa pasta: ela troca só o `Sound Mine.exe`, a `_internal` e a `docs` (DT15). O `%LOCALAPPDATA%\Sound Mine\logs` vale só como reserva, quando a pasta do programa não aceita gravação (decisão de 2026-12-11). Logs antigos que já estejam no `%LOCALAPPDATA%` não são movidos nem apagados. O `empacotamento/conferir_build.py` proíbe a pasta `logs` no programa gerado, para que um log de teste nunca vá junto no zip publicado.
- A pasta é escolhida e criada ao abrir o programa (`SessionFileHandler.prepare`, chamado por `setup_logging`), criando e apagando um arquivo temporário nela. Assim a pasta `logs` existe sempre, mesmo vazia (decisão de 2026-12-12; antes, a pasta só aparecia no primeiro registro). O editor de traduções usa o mesmo registro e segue a mesma regra. A permissão do Windows não é confiável numa simples consulta (`os.access`) em pastas protegidas.
- A localização está no `readme.md`.
- **Mudança em relação à seção 6.5 do relatório**, que previa só o `%LOCALAPPDATA%`: a pasta do programa foi escolhida pelo responsável do projeto, pela facilidade de achar o log, mantendo o `%LOCALAPPDATA%` como reserva para a versão instalada. **Risco aceito:** o log acompanha cópias e compactações da pasta do programa. Ele não contém dados pessoais.
- A rotação usa o `RotatingFileHandler` da biblioteca padrão: 1 MB por arquivo e 3 arquivos antigos (cerca de 4 MB no máximo). Não há dependência nova.
- O arquivo `sound_mine.log` só é criado no primeiro registro (`delay=True`). Nada é enviado pela rede.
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

**Local:** rodando pelo Python, `settings.dat` na pasta do programa, ao lado de `sound_mine.py` (`SETTINGS_PATH`). O arquivo e a cópia `settings.dat.invalido`, criada por versões anteriores, ficam fora do git (`.gitignore`). Se a pasta do programa não aceitar gravação, como numa instalação em `C:\Program Files`, as configurações não são guardadas, e o usuário é avisado. No programa empacotado (executável gerado pelo PyInstaller, `sys.frozen`), o arquivo fica em `%APPDATA%\Sound Mine\settings.dat` (`settings_path()`), fora da pasta do programa, para ser preservado nas atualizações. Se o `%APPDATA%` não existir, vale a pasta do programa.

**Formato:** o conteúdo é montado em JSON (UTF-8), compactado com `zlib` e gravado em base64 (`encode`). Só usa a biblioteca padrão do Python, sem dependência nova. Aberto no Bloco de Notas, o arquivo mostra só letras e números, sem nenhum valor legível. O conteúdo, antes de compactar, é:

```json
{
  "versao": 1,
  "configuracoes": { "language": "system", "memory_mb": 0 },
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
| Maior que 64 KB, base64 inválido, compactação danificada ou que passa de 64 KB ao descompactar ("bomba zip"), UTF-8 ou JSON inválido, chave repetida, estrutura ou versão diferente, verificação que não confere | Todos os padrões. Na hora, um `settings.dat` novo, com os valores padrão, é gravado no lugar do inválido (`save_settings`, com arquivo temporário e `os.replace`). Se a gravação falhar, fica só o registro no log, e o programa tenta de novo na próxima abertura. Cópias `settings.dat.invalido` de versões anteriores não são mexidas. | `TAMPERED` |
| Sem permissão de leitura ou arquivo em uso | Padrões. O arquivo fica como está. | `UNREADABLE` |

- A validação de cada valor (`is_valid` e `settings_from`, em `src/models/settings.py`) usa `OPTIONS`, `RANGES` e os padrões do `Settings`. Números precisam ser inteiros: `true`, `4.5` e `"4"` são recusados. Chaves desconhecidas são ignoradas.
- O log registra só o motivo e os nomes das configurações corrigidas, nunca o caminho nem os valores (DT11).

**Gravação (`save_settings`):** cria a pasta se preciso, grava num arquivo temporário na mesma pasta e só depois substitui o arquivo (`os.replace`). Se falhar, o temporário é apagado, o arquivo anterior fica como estava e é lançado `SettingsSaveError`.

## DT13 — Internacionalização

Regras de comportamento em RN01.2 (`docs/regras_negocio.md`).

**Situação:** implementado. Etapas 1 a 8 concluídas (seção "Etapas", ao final).

**Escolha do sistema:**

- Sistema próprio de tradução, com arquivos de texto `.lang`: um catálogo de frases, arquivos `original=tradução` e um editor de traduções separado.
- O `gettext` (arquivos `.po` e `.mo`) foi descartado. Ele exige gerar o `.mo` a cada mudança, com o Babel ou o Poedit, e o arquivo que o tradutor edita não é o mesmo que o programa lê. O Poedit não tem a acessibilidade com o NVDA comprovada.
- Um arquivo TOML foi descartado porque um único erro de escrita invalida o arquivo inteiro. No `.lang`, cada linha é independente.
- **Nenhuma dependência nova.** Tudo usa a biblioteca padrão do Python (`ast`, `ctypes`, `pathlib`).

**Estrutura:**

```
tradutor.py               editor de traduções, executado separadamente
src/translator/
  catalog.py              leitura, validação e gravação do catálogo e dos .lang
  language.py             idioma atual, detecção do Windows, _() e N_()
  sync.py                 sincronização do catálogo com o código
  session.py              leitura e gravação de um idioma pelo editor
  editor.py               telas do editor de traduções
lang/
  catalogo.txt            frases originais em português, com seções e dicas
  en.lang
  es.lang
```

- `src/translator/` é uma exceção à divisão em `controllers`, `models` e `view` (DT01): é uma parte independente, usada por todas as camadas.
- Os arquivos `.lang` ficam em `lang/`, na raiz, fora de `src/`, como os sons em `sounds/`. São dados, não código.

**Idiomas e códigos:**

| Opção na lista | Valor guardado em `settings.dat` |
|---|---|
| Padrão do sistema | `system` |
| Português | `pt` |
| English | `en` |
| Español | `es` |

- O valor antigo `Português` é convertido para `system`; `inglês` e `espanhol`, para `en` e `es`. A conversão é feita na leitura das configurações (DT12), sem aviso.
- Detecção do idioma do Windows: `GetUserDefaultUILanguage` (kernel32, por `ctypes`), que devolve o idioma de exibição. O idioma principal (`LANGID & 0x3FF`) decide: `0x16` português, `0x09` inglês, `0x0A` espanhol. Qualquer outro valor, ou falha na chamada, resulta em português. É só uma consulta ao Windows, sem executar comandos externos.
- Não há variantes regionais (`en_US`, `es_ES`).

**Formato do `.lang`:**

```
# Tradução do Sound Mine.
# Traduza só o que vem depois do sinal de igual.
# Não altere o que está entre chaves, como {opção}.

@codigo=en
@nome=English

[Menu principal]
# Letra de atalho de "Abrir arquivo" no menu principal.
letra Abrir arquivo=O
Abrir arquivo=Open file
Erro na opção {opção}.=Error in option {opção}.

[Fora do catálogo]
Frase que saiu do programa=Phrase removed from the program
```

- UTF-8, com ou sem BOM (o Bloco de Notas pode gravar o BOM). Aceita quebras de linha do Windows e do Linux.
- Cada linha é `original=tradução`, dividida no **primeiro** `=` sem barra antes. Espaços nas pontas são ignorados.
- Escapes: `\=` para um sinal de igual no original, `\n` para quebra de linha e `\\` para barra invertida. Hoje nenhuma frase mostrada ao usuário contém `=`.
- `#` inicia um comentário ou uma dica. `[Seção]` só organiza o arquivo; a busca é sempre pelo texto original.
- `@codigo` e `@nome` identificam o idioma. **Instalar tradução** usa `@codigo`, e não o nome do arquivo.
- Tradução vazia significa "não traduzida", e a frase aparece em português.
- `[Fora do catálogo]` guarda traduções de frases que saíram do programa, para referência.

**Catálogo (`lang/catalogo.txt`):** lista as frases originais, agrupadas por tela, com dicas para o tradutor (`##` para a nota de uma seção, `#` para a dica de uma frase). As dicas ficam no catálogo, e não no código, que não leva comentários (DT01).

**Uso no código:**

- `_("texto")` traduz no momento do uso. Como a tradução é sempre consultada na hora, a troca de idioma e a recarga do arquivo valem sem reiniciar.
- `N_("texto")` só marca a frase para a sincronização, sem traduzir. É usado em constantes de módulo (por exemplo, as mensagens de `settings_store.py` e os nomes de operação de `errors.py`), que são traduzidas com `_()` quando faladas ou exibidas.
- Marcadores com nome, entre chaves: `formatted("Erro na opção {opção}.", opção=rótulo)` traduz e preenche a frase. Se a frase traduzida falhar ao ser preenchida, é usado o original. O tradutor pode mudar a ordem dos marcadores. f-strings dentro de `_()` não são permitidas, e a sincronização as aponta como erro.
- Plural: as duas formas são frases separadas (`"{n} hora"` e `"{n} horas"`), e o código escolhe pela quantidade. Atende português, inglês e espanhol, que têm só singular e plural.
- Os menus traduzem o rótulo e a letra de cada opção ao exibir e ao falar. A letra é a frase `letra <rótulo original>`, porque nem sempre é a inicial do rótulo (por exemplo, **X** em "Super reverberação"). Por isso, a letra não é marcada com `&` dentro do rótulo.
- **Registro técnico sempre em português:** o nome da operação gravado no log (DT11) é o texto original; o título do erro mostrado ao usuário usa o mesmo texto traduzido.
- Mensagens só para quem desenvolve, como as de `EffectDefinitionError` e a validação de `MenuItem`, não são traduzidas.
- Os botões e avisos dos diálogos nativos do Windows (por exemplo, o Explorador de Arquivos) seguem o idioma do Windows. Só o título e o filtro de arquivos, que são do Sound Mine, são traduzidos.

**Ordem de busca:** para o idioma em uso, vale primeiro `%LOCALAPPDATA%\Sound Mine\lang\<código>.lang` (correção instalada) e depois `lang/<código>.lang` (tradução do programa). Uma frase que falte na correção instalada é procurada na tradução do programa.

**Troca de idioma e recarga:**

- **Salvar configurações** chama `set_language` antes de voltar ao menu principal. Como o `Menu` traduz na hora de mostrar (etapa 4), o menu principal já aparece no idioma novo, sem ser recriado, e "Configurações salvas." é falado no idioma novo. **Cancelar** não muda o idioma. Hoje as configurações só são abertas a partir do menu principal, então não há outras telas abertas nesse momento. Se um dia elas forem abertas de outra tela, as telas abertas que guardam textos prontos precisarão ser atualizadas.
- Um `wx.Timer` (`TRANSLATION_CHECK_MS`, em `src/main.py`), na thread da interface, chama `reload_if_changed` a cada 2 segundos. Ele compara a data de modificação (em nanossegundos) e o tamanho dos arquivos do idioma em uso, o do programa e o instalado. Se mudarem, os arquivos são lidos e validados de novo. Se algum arquivo estiver ilegível (codificação, tamanho, código de outro idioma), a tradução anterior continua valendo, e o aviso vai para o log uma única vez por alteração. Linhas com erro, como na leitura normal, só deixam aquela frase em português. Em português não há recarga. O editor grava com arquivo temporário e `os.replace`, então o programa nunca lê um arquivo pela metade.

**Segurança:** os arquivos de tradução vêm de terceiros e são tratados como não confiáveis.

| Risco | Proteção |
|---|---|
| Arquivo muito grande | Recusado acima de 512 KB; linhas acima de 2.000 caracteres são ignoradas |
| Codificação inválida | Recusado se não for UTF-8 |
| Linha mal escrita (sem `=`, escape inválido) | Só a linha é ignorada, e a frase aparece em português |
| Marcador `{…}` faltando, sobrando ou trocado | A tradução da frase é ignorada. Os marcadores da tradução precisam ser os mesmos do original. A formatação também é protegida: se falhar, usa o original. |
| Original repetido | Vale a primeira linha; as seguintes são ignoradas |
| Letra de atalho vazia, com mais de um caractere ou repetida no mesmo menu | Esse menu usa as letras do português |
| Mensagem enganosa escrita pelo tradutor | Não há proteção automática possível; as traduções distribuídas são revisadas pelo responsável do projeto |
| Execução de código | Nenhuma: o arquivo só é lido como texto. A sincronização lê o código com `ast`, sem executá-lo. |

- Todos os problemas são gravados no log com o número da linha, sem o texto da tradução (DT11).
- **Instalar tradução** valida o arquivo inteiro antes de copiá-lo. Qualquer linha com erro recusa a instalação. A cópia é feita como em DT12: arquivo temporário na mesma pasta e depois `os.replace`.
- Só são aceitos os códigos `en` e `es`. O arquivo é gravado com o nome montado pelo programa (`<código>.lang`), nunca com o nome escolhido pelo usuário.
- As duas opções só aparecem quando `translator_available` (`src/controllers/translations.py`) encontra o `tradutor.exe` na pasta do programa, ou pelo código-fonte. É uma simplificação das configurações, não uma proteção: os arquivos escolhidos continuam sendo validados por inteiro.
- **Restaurar traduções originais** apaga apenas `en.lang` e `es.lang` da pasta do usuário.

**Sincronização (`python -m src.translator.sync`):**

- Lê os arquivos de `src/` com `ast` e encontra as chamadas `_()`, `N_()` e `formatted()` com texto literal. Chamadas com uma constante, como `_(OPEN_FILE)`, são aceitas: a frase é encontrada no `N_()` da constante. Para cada opção com letra, cria também a frase `letra <rótulo>`. Uma opção com letra é `MenuItem("A", N_("rótulo"), ...)`, uma tupla `("A", N_("rótulo"), ...)` (como `VOLUME_ITEMS`) ou `EffectSpec(key="E", label=N_("Eco"), ...)`.
- Frases novas entram no catálogo na seção ligada ao arquivo de origem, por uma tabela em `sync.py` (por exemplo, `main_menu.py` → "Menu principal"). Arquivos fora da tabela mandam as frases para `[Novas frases]`. Frases que já estão no catálogo nunca são movidas, então uma reorganização feita à mão é respeitada.
- Frases que saíram do código vão para `[Fora do catálogo]` nos `.lang`, com a tradução preservada.
- Aponta como erro: f-string marcada para tradução, arquivo de código que não pode ser lido, marcadores da tradução diferentes do original, letra com mais de um caractere e letra repetida num mesmo menu. Um menu, para essa conferência, é qualquer lista ou tupla escrita no código com duas ou mais opções com letra. O menu "Qual efeito" é montado juntando listas diferentes (volume e catálogo de efeitos), então a repetição entre um efeito e uma opção de volume só é percebida pelo programa, que volta às letras originais naquele menu e registra o aviso no log. Uma letra sem tradução conta como a letra original na conferência.
- Ao final, mostra um resumo: frases novas e removidas do catálogo e, por idioma, quantas estão sem tradução, fora do catálogo e com erro, seguidas da lista dos erros. Termina com código 1 quando há erros, para poder ser usada em testes automáticos.
- O catálogo e os `.lang` são regravados por inteiro, em UTF-8 e sem BOM, com arquivo temporário e `os.replace`. Cada `.lang` mantém as traduções existentes, inclusive as que estão com marcadores errados, para o tradutor corrigir.
- Um `.lang` com linha mal escrita (sem `=`, barra invertida inválida, linha longa demais) **não é regravado**, para não perder o trabalho do tradutor. A linha aparece no resumo.
- Frases da seção `[Novas frases]` não recebem a localização no código, porque ela não interessa ao tradutor, que vê só a frase original e a dica, quando houver. As letras de atalho recebem uma dica que cita a opção.

**Editor de traduções (`python tradutor.py`):**

- Programa separado, com janela própria ("Editor de traduções - *versão*"). Usa o `ScreenManager`, a fala, os sons e as mensagens do próprio Sound Mine, para ter o mesmo comportamento com o NVDA. Usa as configurações padrão (sons ligados), sem ler o `settings.dat`.
- **Lista principal:** um item por idioma ("English: 5 pendentes de 9", "English: completa" ou "English: indisponível" quando o arquivo tem erro), **Sincronizar frases com o programa** e **Sair**. Esc fecha o editor.
- **Lista do idioma:** "Traduzir todas as pendentes: *N*" (só quando há pendentes), uma linha por seção ("Menu principal: 3 pendentes de 8" ou "Menu principal: completa") e **Voltar**.
- **Lista da seção:** uma linha por frase, com a tradução atual ou "pendente" ("Sair: Exit", "Abrir arquivo: pendente"), e **Voltar**. Ao voltar de uma frase, a lista fica na frase editada.
- **Formulário da frase** (título "Menu principal, frase 3 de 8"), no padrão dos formulários de configurações (DT02), sem seletor de guias:
  - **Original em português**: só leitura; fala a frase e, se houver, a dica ("Abrir arquivo Dica: ...").
  - **Tradução para English**: caixa de edição nativa (`TextField`). Enter nela equivale a **Salvar e próxima**. Esc desfaz a edição; um segundo Esc volta à lista sem gravar.
  - Botões **Salvar e próxima**, **Salvar e próxima pendente**, **Salvar e anterior**, **Voltar para a lista** (não grava) e **Copiar original**.
  - **Copiar original** e o atalho `Ctrl+Shift+C`, que funciona em qualquer campo do formulário, copiam só a frase original, sem a dica, para a área de transferência e falam "Original copiado." (ou "Não foi possível copiar o original."). `Ctrl+C` não foi usado, para não atrapalhar o copiar dentro da caixa de tradução. O `F1` mostra as teclas do formulário, inclusive esse atalho. Peças: `Command.COPY` (`src/view/keys.py`) e os parâmetros `on_copy` e `help_lines` do `SettingsForm`.
  - No fim da lista, fala "Fim da lista." e volta à lista. Sem mais pendentes, fala "Não há mais frases pendentes nesta lista." Na primeira frase, **Salvar e anterior** grava e fala "Esta é a primeira frase.", sem sair.
- Grava o `.lang` a cada frase alterada, pela sessão de tradução (`src/translator/session.py`), no mesmo formato da sincronização. Com o Sound Mine aberto no mesmo idioma, a tradução nova passa a valer sozinha (etapa 5).
- **Conferências antes de gravar:** letra de atalho com mais de um caractere e tradução longa demais para a linha do `.lang` são recusadas, com aviso falado. Marcadores diferentes do original e letra já usada em outra opção do mesmo menu pedem confirmação ("Salvar assim mesmo?", com **Não** selecionado). A conferência das letras usa os menus encontrados no código, ou, no `tradutor.exe`, os da lista de frases incluída nele.
- Um `.lang` com linha mal escrita não é aberto: o editor informa o arquivo, a linha e o motivo e pede a correção no Bloco de Notas, para não perder o trabalho do tradutor ao regravar.
- Tem a opção **Sincronizar frases com o programa**, que faz o mesmo que `python -m src.translator.sync` e mostra o resumo numa caixa de mensagem. No `tradutor.exe`, usa a lista de frases incluída nele.
- **Executável (`tradutor.exe`):** arquivo único, gerado por `empacotamento/tradutor.spec`. Na geração, `src/translator/phrases.py` reúne o catálogo, as letras e os menus em `frases.json`, que vai dentro do executável; o código-fonte não vai. Se o catálogo estiver diferente do código, a geração para e pede a sincronização.
- O `tradutor.exe` grava em `traducoes`, ao lado dele. Na primeira abertura, a pasta recebe as traduções que acompanham o editor. Depois disso, o trabalho do tradutor não é substituído: para receber frases novas, ele troca o `tradutor.exe` pelo novo e usa **Sincronizar frases com o programa**.
- Não cria idiomas novos: o programa só oferece português, inglês e espanhol. Um idioma novo exige uma versão nova do programa.
- Os textos do editor ficam em português e não são traduzidos: quem traduz a partir do português precisa ler português.

**Peças novas usadas pelo editor, reaproveitáveis no programa:**

- **Lista sem letras de atalho** (`ListModel`, em `src/controllers/list_model.py`, e `ListScreen`, em `src/view/list_screen.py`), para listas longas, em que o `Menu` não serve porque exige uma letra diferente por opção. Ao abrir, fala o aviso pendente (se houver), a introdução e o item atual. Setas navegam, com som de navegação e de borda; Home e End vão às pontas; uma letra vai ao próximo item que começa com ela (sem diferenciar acentos) e não abre nada, como nas confirmações (DT09); Enter abre; Esc volta; F1 mostra a ajuda. Depois de abrir um item, a lista é atualizada.
- **Campos novos do formulário** (`src/controllers/settings.py`): `InfoField`, só leitura e sem valor guardado, e `TextField`, texto livre numa caixa de edição nativa, com tamanho máximo, sem quebras de linha e com ação opcional para o Enter.

**Testes:** leitura do `.lang` (escapes, linhas inválidas, limites, BOM), marcadores, letras repetidas, ordem de busca, conversão dos valores antigos do idioma, detecção do Windows (com a chamada simulada), troca de idioma sem reiniciar, recarga, instalação e restauração. `tests/test_repository_translations.py` confere o repositório sem gravar nada: nenhuma f-string marcada, toda frase marcada no código está no catálogo, o catálogo não tem frase que saiu do código, e cada `.lang` tem o código do idioma certo, nenhuma linha com erro, todas as frases do catálogo e nenhuma letra repetida. Quando falha, a mensagem mostra o arquivo e a linha da frase e o comando da sincronização. Assim, esquecer de sincronizar depois de marcar uma frase faz o `unittest` e o GitHub Actions falharem. Uma frase que não foi marcada continua sem aviso.

**Etapas:**

1. Base: `src/translator/` (leitura do `.lang`, `_()`, `N_()`, detecção do Windows) e os códigos do idioma nas configurações, com a conversão dos valores antigos. **Concluída:** `catalog.py` (`read_lang`, `parse_lang`) e `language.py` (`Translator`, `set_language`, `_`, `N_`, `formatted`, `language_text`). O campo Idioma mostra os nomes dos idiomas (`OptionField.texts`). A interface ainda não chama `set_language` nem `_()`; isso começa na etapa 2.
2. Sincronização, com as frases do menu principal marcadas. **Concluída:** `sync.py` (`extract`, `synchronize`, `report_lines`). A ordem foi trocada a pedido do responsável do projeto: a ferramenta vem antes da tradução da interface.
3. Editor de traduções. **Concluída:** `tradutor.py`, `src/translator/editor.py`, `src/translator/session.py`, a lista sem letras e os campos `InfoField` e `TextField`.
4. Menu principal traduzido na interface: o programa aplica o idioma ao abrir, e os menus traduzem rótulos e letras. **Concluída:** `load_startup_settings` chama `set_language`. `Menu` ganhou `display_title`, `item_label`, `item_key` e `letters()`, e `opening_message` e `item_text` passaram a traduzir; o `MenuNavigator` procura pela letra traduzida. `MenuItem.label` e `MenuItem.key` continuam com o original, que é o que vai para o registro técnico. Letras traduzidas inválidas usam a letra original daquela opção; letras repetidas no menu fazem o menu inteiro usar as letras originais, com um único aviso no log por idioma e menu.
5. Troca de idioma sem reiniciar e recarga automática. **Concluída.**
6. Restante do programa, módulo por módulo, na ordem: configurações, menu de edição, efeitos, mini player, mensagens de erro. Cada módulo é sincronizado, traduzido no editor e validado com o NVDA antes do próximo.
   - **Configurações — concluído.** O `SettingsForm` guarda os textos originais e traduz na hora de mostrar e de falar: `display_title`, `tab_message` ("Guia {guia}  ({posição} de {total})"), `text_of` e `value_of` (marcado, não marcado, em branco, `zero_text`, a palavra do sufixo, e as opções sem texto próprio, como Estéreo e Mono). Os valores guardados nas configurações continuam os originais. A tela traduz os rótulos dos controles nativos e as mensagens de texto ou valor inválido e de edição cancelada. `user_message` traduz a razão e a dica dos erros do Sound Mine, e as mensagens de carregar e salvar as configurações estão marcadas. Isso vale também para os formulários de efeitos e de fundo sonoro, quando forem marcados.
   - **Menu de edição — concluído.** Marcados o menu de edição e os submenus (Remover, Misturar, Adição de áudio, Fundo sonoro), a confirmação de saída do editor, a de desfazer, o formulário de fundo sonoro, a tela de salvamento, o andamento do salvamento, as janelas de abrir e salvar arquivo, a linha de estado do editor ("{arquivo} - cursor em {posição} de {duração}") e as ajudas do F1 dos menus, do editor e das confirmações. O `Menu` ganhou o campo `question`: sem `intro`, a abertura é "título traduzido. pergunta traduzida", o que evita montar a frase no código. A `Confirmation` traduz título, pergunta e opções na hora de mostrar, e a letra procura a inicial da opção traduzida (Yes, No); o registro técnico continua com o rótulo original. Frases com posição usam um marcador: "Arquivo adicionado {posição}." recebe "no início", "no cursor" ou "no final", também traduzidos. As ajudas e confirmações comuns a vários menus ficam na seção "Ajuda e confirmações" do catálogo. Ficam para o módulo de mensagens de erro as razões e dicas dos erros de edição, abertura e salvamento, e o título das janelas de erro.
   - **Efeitos — concluído.** Marcados o menu "Qual efeito" (agora com `question`), os nomes dos efeitos, o formulário de duração do fade, o processamento em segundo plano, a confirmação de substituição, a prévia (textos, ajuda e linha de estado) e as opções do efeito. O código guarda o nome original do efeito, que também vai para o registro técnico; as frases recebem o nome traduzido por marcadores (`{efeito}`, `{anterior}`, `{novo}`). Os erros próprios dos efeitos (substituição, duração maior que o trecho, erro interno) foram marcados junto. O `help_text` dos efeitos não aparece na interface e não foi marcado.
   - **Mini player — marcado.** Estados (Reproduzindo, Pausado, Aguardando saída de som), início e fim do som, avisos da saída de som, linha de estado, teclas e ajuda do F1, na seção "Mini player" do catálogo. O tempo (`clock_time`) só tem números e não é traduzido. Falta a validação com o NVDA.
   - **Mensagens de erro — concluído.** Marcados com `N_` os motivos e as orientações dos erros de edição (`audio_edit.py`), abertura e reprodução (`audio_player.py`), salvamento (`audio_save.py`) e volume (`effects/volume.py`), os nomes das operações e a orientação de memória (`errors.py`). Os textos continuam guardados em português na exceção e são traduzidos só por `user_message`; o registro técnico não muda. `SoundMineError` ganhou `values`, para frases com marcadores: "O arquivo será salvo no formato {formato}, definido nas configurações." e "Use a extensão {extensão}." substituem a f-string antiga, e `str(erro)` continua com o texto preenchido em português. `error_title` usa "Erro ao {operação}", com a operação traduzida, e `unexpected_option_message` usa "Ocorreu um erro inesperado na opção {opção}. Tente novamente.". As dicas do catálogo explicam as frases que completam o título e o comando que não deve ser traduzido.
7. Instalar tradução e Restaurar traduções originais. **Concluída:**
   - `src/translator/install.py`: `check_translation` lê o arquivo com os mesmos limites do `.lang` (512 KB, UTF-8) e recusa arquivo sem `@codigo`, português, idioma não oferecido, qualquer linha com problema e letra de atalho que não seja uma única letra ou número. Os problemas vão para o log com o número da linha, sem o texto. `install` grava em `<pasta do usuário>\<código>.lang` o texto já validado (não lê o arquivo de novo), com `write_text` (temporário e `os.replace`). `restore` apaga só `en.lang` e `es.lang`.
   - `src/controllers/translations.py`: ações dos botões. A troca de uma correção instalada e a restauração usam a confirmação Sim/Não com **Não** selecionado; ao responder, a confirmação é fechada antes da ação. Depois de instalar ou restaurar, `reload_if_changed` aplica a mudança na hora, se for o idioma em uso.
   - O formulário de configurações aceita botões dentro de uma guia (`ButtonField` em `SettingsTab`); os dois botões ficam logo abaixo de Idioma. `Confirmation` e `yes_no` ganharam `values`, para perguntas com marcadores. `choose_translation_file` (`src/view/file_dialog.py`) abre o Explorador com o título "Instalar tradução" e o filtro `*.lang`.
8. Guia do tradutor e atualização do `readme.md`. **Guia feito:** a pedido do responsável do projeto, em Word e fora do repositório (`D:\sound mine\Guia do tradutor do Sound Mine.docx`). O `readme.md` ganhou a seção Idiomas (escolha do idioma, correções de tradução e editor de traduções).

## DT14 — Plataforma: apenas 64 bits

**Decisão (2026-12-11):** o Sound Mine é feito apenas para Windows 10 e 11 de 64 bits (x64). Não há versão de 32 bits.

- Desenvolvimento, testes e build usam o Python de 64 bits.
- O Sound Mine é distribuído só como portable, sem instalador (decisão de 2026-12-11). Não há bloqueio próprio de arquitetura: num Windows de 32 bits, o próprio Windows recusa abrir o `Sound Mine.exe`. O Windows em processador ARM roda o programa x64 por emulação. Essa combinação ainda não foi testada com o NVDA.
- O build do editor de traduções, quando for criado, segue a mesma regra.

**Como a regra é garantida:**

- `empacotamento/sound_mine.spec` para o build com erro se o Python não for de 64 bits.
- `empacotamento/requisitos-build.txt` só tem os hashes dos pacotes `win_amd64`: num Python de 32 bits, a instalação falha.
- O `.spec` exclui as DLLs de 32 bits dos leitores de tela e da saída de áudio, e `empacotamento/conferir_build.py` exige as DLLs de 64 bits.
- O GitHub Actions roda os testes com o Python de 64 bits (`architecture: x64`).

O código do programa não tem nenhum caminho próprio para 32 bits. A escolha da DLL de 32 ou 64 bits de cada leitor de tela é feita pela própria `accessible_output2`.

## DT15 — Manuais e novidades no pacote

**Decisão (2026-12-12):** o portable leva os manuais e as novidades em português, inglês e espanhol na pasta `docs`, ao lado do `Sound Mine.exe`. Esses arquivos só chegam ao usuário junto com uma nova versão do programa. Não há atualização separada para eles.

- Os arquivos ficam no repositório na pasta `documentação/`, com os nomes definidos pelo responsável do projeto: `changelog.txt`, `changelogES.txt`, `changes_en.txt`, `manual_de_uso.txt`, `manual_de_utilización.txt` e `user_manual.txt`. A pasta `docs/` do repositório continua sendo a documentação de desenvolvimento e não vai para o pacote.
- `empacotamento/sound_mine.spec` copia os `.txt` de `documentação/` para `Sound Mine\docs` depois do PyInstaller, porque os arquivos de dados do PyInstaller sempre vão para a `_internal`. O build para com erro se não houver nenhum manual.
- `empacotamento/conferir_build.py` compara cada arquivo de `docs` com o original pelo SHA-256 e acusa qualquer arquivo a mais.
- A atualização do portable (`src/models/update_portable.py`) troca a pasta `docs` com a mesma proteção do `Sound Mine.exe` e da `_internal`: a pasta anterior vira `docs.antigo`, é restaurada se a troca falhar e é recuperada se a troca for interrompida. Um portable sem `docs` ganha a pasta na atualização. Um pacote sem `docs` não mexe na pasta que o usuário já tem.
- Em caso de falha, a restauração desfaz só o que foi de fato movido. Antes, se um `.antigo` de uma atualização anterior não pudesse ser apagado, o programa em uso podia ser trocado pela cópia antiga.

**Nome do pacote (decisão de 2026-12-12):** o pacote publicado na release do GitHub se chama `SoundMine.zip`, sem a versão no nome. A versão vem só da tag (`vX.Y.Z`). O nome não tem espaço porque o GitHub troca espaços por pontos nos arquivos de uma release.

- `src/models/update_check.py` aceita só o arquivo `SoundMine.zip` e exige que o endereço dele seja exatamente `https://github.com/jairoconceicao32/sound-mine/releases/download/<tag>/SoundMine.zip`. Isso substitui a antiga comparação da versão do nome com a tag: um arquivo de outra versão ou de outro repositório é recusado. A conferência pelo SHA-256 informado pelo GitHub continua.
- Cópias geradas com a regra anterior (`SoundMine-X.Y.Z-portable.zip`) não reconhecem releases com o nome novo. Como nenhuma release tinha sido publicada, ninguém ficou sem atualização.
- O script de geração de versão, fora do repositório, grava o pacote em `versoes\X.Y.Z\SoundMine.zip`. A pasta local por versão continua, para que um build novo não sobrescreva o anterior.

## DT16 — Novidades da atualização no idioma do programa

**Decisão (2026-12-13, revista em 2026-12-15):** a opção "Conferir novidades" mostra só o texto do idioma em uso no programa.

- A partir da versão seguinte à 1.1.1, as novidades vêm do campo `novidades` do `versao.json` (DT18), com um texto para cada código de arquivo `.lang` (`pt`, `en` e `es`). O `gerar_versao_json.py`, fora do repositório, copia esses textos do bloco `V X.Y.Z` de cada changelog (`documentação/changelog.txt`, `changes_en.txt` e `changelogES.txt`).
- `notes_for` em `src/models/update_check.py` escolhe o texto de `current_language()`. Se o texto do idioma não existir ou estiver vazio, mostra o texto em português. Se também não houver texto em português, aparece a mensagem de que não há novidades.
- O limite de 20.000 caracteres vale para o texto mostrado.
- Quem consulta as novidades é a versão instalada. As versões 1.0.1 a 1.1.1 leem a descrição da release pela API do GitHub, com as linhas de marcação `[pt]`, `[en]` e `[es]`. Por isso a descrição da release continua sendo escrita com as marcações. A versão 1.0.0 mostra a descrição inteira, com as marcações.

## DT17 — Atalho na área de trabalho

**Decisão (2026-12-13):** o portable oferece criar um atalho na área de trabalho na primeira abertura e depois de a pasta do programa ser movida (RN04).

- `src/models/desktop_shortcut.py` cria, lê e apaga o atalho pela interface do próprio Windows (`IShellLinkW` e `IPersistFile`, por COM), chamada com `ctypes`. Não há dependência nova nem processo externo: PowerShell ou WScript abririam outro programa, e `pywin32` ou `comtypes` seriam dependências só para isso.
- A pasta da área de trabalho vem de `SHGetKnownFolderPath(FOLDERID_Desktop)`, e não de `%USERPROFILE%\Desktop`, para funcionar quando a área de trabalho está no OneDrive ou em outra pasta.
- O atalho aponta para `sys.executable`, com a pasta do programa como pasta de início e o ícone do próprio exe. O nome é sempre `Sound Mine.lnk`.
- Antes de apagar, o programa lê o destino do atalho e só apaga se ele for o `Sound Mine.exe` da pasta anterior (comparação sem diferenciar maiúsculas e minúsculas e pelo nome longo do caminho, porque o Windows pode informar a mesma pasta pelo nome curto, como `RUNNER~1`).
- A pasta em que a pergunta foi feita fica em `%APPDATA%\Sound Mine\shortcut.txt` (`src/models/shortcut_record.py`), gravada com arquivo temporário e `os.replace`. Não fica no `settings.dat` porque não é uma configuração do usuário e todo campo do `settings.dat` aparece no formulário de configurações. Assim, restaurar as configurações não faz a pergunta voltar.
- Um `shortcut.txt` ilegível, grande demais (mais de 64 KB) ou com um caminho que não seja absoluto é tratado como ausente: o programa pergunta de novo. Alterar esse arquivo por fora, no pior caso, faz a pergunta voltar ou apaga um `Sound Mine.lnk` que aponte para o caminho escrito nele.
- `src/controllers/shortcut_offer.py` decide se pergunta e é chamado ao fim da tela de abertura, antes do menu principal. Qualquer falha (área de trabalho não encontrada, atalho que não pode ser lido, apagado ou gravado) fica registrada no log, e o programa segue para o menu principal.

## DT18 — Verificação pelo versao.json e correções de tradução publicadas

**Decisão (2026-12-15):** a verificação de atualizações deixa de usar a API do GitHub e passa a ler arquivos publicados nas releases. Junto com ela, o programa procura correções de tradução para a versão instalada.

**Motivo:** a API do GitHub sem autenticação aceita 60 consultas por hora por endereço IP. Em redes compartilhadas, o limite pode ser atingido, e a verificação falha com "O serviço de atualizações não respondeu corretamente". O endereço de download das releases não tem esse limite.

**versao.json:**

- Cada release do programa leva o arquivo `versao.json`, além do `SoundMine.zip`. O programa lê `https://github.com/jairoconceicao32/sound-mine/releases/latest/download/versao.json`. Esse endereço sempre aponta para a última release publicada, ignorando rascunhos e pré-lançamentos.
- Campos: `versao` (X.Y.Z), `tag` (precisa ser `vX.Y.Z` da mesma versão), `pacote` (`nome` = `SoundMine.zip`, `tamanho` em bytes, `sha256` em hexadecimal minúsculo) e `novidades` (DT16, opcional). O endereço do zip é montado pelo programa a partir da tag, e nunca lido do arquivo.
- O GitHub redireciona o endereço `latest` para o endereço da release. O programa guarda os redirecionamentos e exige que um deles seja `.../releases/download/vX.Y.Z/versao.json` da mesma versão descrita no arquivo. Isso recusa um `versao.json` copiado de outra versão por engano.
- Redirecionamentos só com HTTPS. Resposta de até 1 MB. Erro 404 (nenhuma release ou release sem `versao.json`) significa "sem atualização", sem nova consulta à API.
- As versões 1.0.0, 1.0.1 e 1.1.1 continuam usando a API. Por isso as releases seguem publicando o `SoundMine.zip` com a descrição marcada por idioma.
- O `gerar-versao.ps1`, fora do repositório, gera o `versao.json` com o `gerar_versao_json.py` e acrescenta a impressão digital dele ao `SHA256.txt`.

**Correções de tradução publicadas (RN01.2):**

- Ficam numa release fixa chamada `traducoes`, marcada como pré-lançamento, para nunca ser tomada como versão do programa. As releases do programa já publicadas não mudam.
- Cada versão do programa tem a própria lista, `traducoes-X.Y.Z.json`, com `versao` e `traducoes` (lista de `idioma`, `nome` = `idioma-X.Y.Z.lang`, `tamanho` e `sha256`). O programa lê só a lista da própria versão. Erro 404 significa que não há correções.
- `src/models/update_translations.py` baixa cada arquivo com o tamanho da lista como limite (no máximo 512 KB, o limite de um `.lang`), confere o tamanho e a impressão digital, valida o texto com `check_text` (a mesma validação de **Instalar tradução**) e confere se o idioma do conteúdo é o da lista. Depois, grava com `install` em `%LOCALAPPDATA%\Sound Mine\lang`. A troca de tradução com o programa aberto aplica a correção (`reload_if_changed`).
- O registro `traducoes_baixadas.json`, na mesma pasta, guarda a versão do programa e, para cada idioma, a impressão digital publicada e a do arquivo gravado. A publicada evita baixar de novo a mesma correção. A gravada separa a correção baixada de uma tradução instalada pelo usuário: se o arquivo do idioma existir e for diferente do gravado, ele é do usuário, e a correção não é aplicada.
- Ao abrir o programa empacotado, `forget_old` compara a versão do registro com a instalada. Se for outra, apaga só os arquivos iguais aos gravados e zera o registro. Isso roda antes da verificação e também quando a verificação automática está desativada, para que uma correção antiga nunca se sobreponha às frases de uma versão nova.
- A procura roda na mesma thread da verificação do programa, depois dela. Uma falha nas correções não muda o resultado da verificação do programa. O aviso "Tradução atualizada." é falado sem interromper, depois da fala da verificação ou da oferta de atualização.
- A opção 2 do `gerar-versao.bat`, fora do repositório, pede a versão e o arquivo, valida um `.lang`, copia o arquivo para `sound-mine-build\traducoes\X.Y.Z` com o nome `idioma-X.Y.Z.lang` e gera de novo a lista com todos os idiomas dessa pasta.
- Ainda não há assinatura dos arquivos: a impressão digital protege contra arquivo corrompido, mas não contra alguém com acesso à conta do GitHub.
