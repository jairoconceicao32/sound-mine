# Sistema de efeitos

## 1. Objetivo

Validar se os efeitos de áudio disponíveis no Sound Mine são aplicados corretamente, verificando o processamento do áudio inteiro ou de trechos selecionados, o respeito aos parâmetros configurados e a integridade do áudio original durante as operações de prévia e confirmação.

## 2. Pré-condições

* Possuir arquivos de áudio válidos para a execução dos testes;
* Possuir arquivos de áudio com diferentes durações;
* Conhecer os efeitos disponíveis no sistema;
* Ter acesso às opções de configuração dos efeitos;
* Possuir arquivos com e sem trechos selecionados para validação.

## 3. Dados para validação

* Arquivos de áudio nos formatos MP3, M4A, OGG e WAV;
* Arquivos de áudio de curta, média e longa duração;
* Áudios sem seleção de trechos;
* Áudios com trechos selecionados;
* Parâmetros padrão e personalizados dos efeitos;
* Diferentes efeitos disponíveis no Sound Mine.

## 4. Cenários para validação

### CT01 - Aplicação de efeito no áudio inteiro

Dado um arquivo de áudio carregado no Sound Mine sem nenhum trecho selecionado,

Quando um efeito for escolhido e sua aplicação for confirmada,

Então o efeito deve ser aplicado corretamente em toda a extensão do áudio,

E o áudio resultante deve preservar sua integridade.

### CT02 - Aplicação de efeito em trecho selecionado

Dado um arquivo de áudio carregado no Sound Mine com um trecho selecionado,

Quando um efeito for escolhido e sua aplicação for confirmada,

Então o efeito deve ser aplicado somente ao trecho selecionado,

E as partes não selecionadas devem permanecer inalteradas.

### CT03 - Aplicação de efeito com parâmetros personalizados

Dado um efeito que permita a configuração de parâmetros,

Quando forem informados valores personalizados e a aplicação for confirmada,

Então o efeito deve ser processado respeitando os parâmetros informados,

E o resultado deve corresponder às configurações estabelecidas.

### CT04 - Aplicação de diferentes efeitos

Dado um arquivo de áudio carregado no Sound Mine,

Quando diferentes efeitos disponíveis forem aplicados individualmente,

Então cada efeito deve produzir o processamento correspondente à sua finalidade,

E o sistema deve manter a integridade do áudio após cada operação.

### CT05 - Preservação do áudio original durante a prévia

Dado um arquivo de áudio carregado no Sound Mine,

Quando um efeito for configurado e sua prévia for reproduzida,

Então o sistema deve permitir a reprodução do resultado processado sem modificar definitivamente o áudio original,

E o áudio original deve permanecer preservado até a confirmação da operação.

### CT06 - Cancelamento da aplicação de efeito

Dado um efeito configurado e com prévia disponível,

Quando a operação for cancelada antes da confirmação,

Então as alterações não devem ser aplicadas definitivamente,

E o áudio original deve permanecer inalterado,

E o usuário deve retornar às opções do efeito.

### CT07 - Confirmação da aplicação de efeito

Dado um efeito configurado e previamente reproduzido,

Quando o usuário confirmar a aplicação,

Então as alterações devem ser efetivadas no áudio,

E o resultado processado deve permanecer disponível no editor.

### CT08 - Aplicação de efeito em arquivo de longa duração

Dado um arquivo de áudio válido com duração superior a 30 minutos,

Quando um efeito for aplicado e confirmado,

Então o processamento deve ser concluído corretamente,

E o sistema deve respeitar os limites de memória e as configurações estabelecidas,

E o áudio resultante deve preservar sua integridade.