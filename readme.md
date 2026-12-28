# Sound Mine

Mini editor de áudio projetado para ser simples e intuitivo.

Inspirado no MiniGrave, do DOSVOX, o Sound Mine tem como objetivo oferecer uma solução mais simples para edição de áudio, sem exigir que o usuário recorra a ferramentas robustas e complexas.

O projeto não visa competir com os editores disponíveis no mercado, mas oferecer uma alternativa para quem busca praticidade e agilidade na realização de edições simples de áudio.

## Sobre o projeto

O Sound Mine está sendo desenvolvido com foco na simplicidade de utilização, priorizando uma navegação intuitiva por teclado e uma experiência acessível.

## Requisitos

Windows 10 ou 11 de 64 bits. O Sound Mine não tem versão de 32 bits.

## Preparar o ambiente de desenvolvimento

Use Python de 64 bits. A matriz de testes do projeto cobre Python 3.12, 3.13 e 3.14.
Na pasta do projeto, execute:

```powershell
python preparar_ambiente.py
```

O comando cria a pasta `.venv` com a versão do Python usada para executá-lo e
instala as dependências de `requirements.txt` compatíveis com essa versão.
É necessário acesso à internet na primeira instalação. Para escolher uma versão
específica, se o lançador `py` estiver instalado, use, por exemplo:

```powershell
py -3.14 preparar_ambiente.py --venv .venv314
```

Cada máquina deve criar seu próprio ambiente. Não copie a pasta `venv` nem
extraia um `venv.zip`: os caminhos e as bibliotecas compiladas dependem da
instalação local do Python. Se uma pasta de ambiente já usar outra versão, o
comando avisa e a preserva; escolha uma pasta diferente com `--venv`.

Para abrir o programa e executar os testes com o ambiente padrão:

```powershell
.\.venv\Scripts\python.exe sound_mine.py
.\.venv\Scripts\python.exe -m unittest
```

Não é necessário ativar o ambiente. Para abri-lo em uma sessão do PowerShell,
use `. .\.venv\Scripts\Activate.ps1`.

## Compatibilidade com leitores de tela

O Sound Mine busca oferecer compatibilidade com NVDA, JAWS e outras tecnologias assistivas disponíveis no mercado.

## Funcionalidades do programa

- **Abertura de arquivos:** seleção de arquivos por meio do Explorador de Arquivos do Windows.
- **Formatos suportados:** MP3, M4A, WAV e OGG.
- **Reprodução de áudio:** reprodução e pausa utilizando a tecla Espaço.
- **Edição de áudio:** operações básicas, como cortes e adição de músicas.
- **Navegação por teclado:** acesso às opções por meio de letras e setas do teclado.
- **Ajuda integrada:** consulta aos comandos disponíveis utilizando a tecla F1.
- **Configurações:** seleção de idioma, formato de saída e qualidade de áudio.
- **Sons de interface:** efeitos sonoros para inicialização, encerramento e navegação pelos menus.

## Idiomas

O Sound Mine é escrito em português e oferece traduções para inglês (English) e espanhol (Español).

- O idioma é escolhido em **Configurações**, guia **Geral**, campo **Idioma**.
- Com a opção **Padrão do sistema**, o Sound Mine usa o idioma de exibição do Windows. Se não houver tradução para ele, usa o português.
- A troca de idioma vale ao ativar **Salvar configurações**, sem reiniciar o programa.
- Uma frase ainda sem tradução aparece em português, e o restante continua no idioma escolhido.

### Correções de tradução

As correções de tradução são baixadas e instaladas automaticamente, junto com a verificação de atualizações.

### Para tradutores

No `tradutor.exe`, as traduções ficam na pasta `traducoes`, ao lado dele; no código-fonte, na pasta `lang`. O arquivo `catalogo.txt` lista as frases originais, e `en.lang` e `es.lang` guardam as traduções. O editor de traduções, acessível pelo teclado e com o NVDA, é aberto com:

```
tradutor.exe
```

Fornecido pelo responsável do programa a quem for contribuir com traduções pro software.

Para testar uma tradução no Sound Mine, deixe o `tradutor.exe` na mesma pasta do `Sound Mine.exe`. Em **Configurações**, guia **Geral**, aparecem as opções **Instalar tradução**, para escolher o arquivo `.lang` da pasta `traducoes`, e **Restaurar traduções originais**.

Para traduzir, peça o guia do tradutor ao responsável do projeto. Ele explica o editor e as regras de tradução.

## Registro de erros

Quando ocorre um erro, o Sound Mine grava um registro técnico no arquivo `sound_mine.log`, na pasta `logs`, dentro da própria pasta do Sound Mine. Na versão portable, essa pasta fica ao lado do `Sound Mine.exe`.

Se a pasta do programa não permitir gravação (por exemplo, uma pasta dentro de `C:\Program Files`), o registro é gravado automaticamente em:

```
%LOCALAPPDATA%\Sound Mine\logs\sound_mine.log
```

Para abrir essa pasta de reserva, pressione `Windows + R`, digite `%LOCALAPPDATA%\Sound Mine\logs` e pressione Enter. A pasta `logs` é criada ao abrir o programa e fica vazia enquanto não houver erros. O arquivo `sound_mine.log` só é criado depois do primeiro erro.

O registro ajuda a investigar problemas e pode ser enviado a quem desenvolve o programa. Ele fica apenas no seu computador e não guarda nomes de arquivos, nomes de pastas pessoais, o conteúdo dos áudios, os textos falados pelo programa nem o nome dos dispositivos de som. Do arquivo de áudio, registra apenas a extensão e o tamanho. O arquivo é limitado a 1 MB, com até 3 cópias anteriores. O registro é sempre gravado em português, qualquer que seja o idioma escolhido.

## Status do projeto

O Sound Mine está em constante evolução. Novas funcionalidades, melhorias e ajustes serão implementados gradualmente, conforme o desenvolvimento do projeto e o retorno dos usuários.

## Licença

O Sound Mine é software livre, distribuído sob a **GNU General Public License, versão 3 ou posterior** (GPL-3.0-or-later). O texto completo está no arquivo [`LICENSE`](LICENSE).

Você pode usar, estudar, modificar e redistribuir o programa. Versões modificadas que forem distribuídas também precisam ser distribuídas sob a GPL, com o código-fonte disponível.

O Sound Mine usa bibliotecas de terceiros, cada uma com a própria licença: wxPython (wxWindows Library Licence), accessible_output2 (MIT), PyAV (BSD-3, com o FFmpeg em LGPL/GPL), soundfile (BSD-3, com a libsndfile em LGPL), sounddevice (MIT, com o PortAudio) e NumPy (BSD-3). As licenças acompanham cada pacote instalado pelo `pip`.
