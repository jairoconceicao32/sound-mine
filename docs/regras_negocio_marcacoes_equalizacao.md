# Sound Mine

# Regras de Negócio — Marcações e Equalização

Este documento apresenta as regras de negócio e os critérios de aceitabilidade e não aceitabilidade definidos para a evolução do sistema de marcações e para a implementação dos recursos de equalização de graves e agudos do Sound Mine.

---

## RN01 — Melhorias no sistema de marcações

O sistema atual de marcações do player permite marcar uma posição específica do áudio. A proposta é aprimorar esse mecanismo para que o usuário possa definir uma posição inicial e uma posição final, delimitando um trecho específico do arquivo.

Com essa melhoria, será possível selecionar trechos do áudio para utilizá-los em operações de edição.

A evolução do sistema poderá ocorrer gradualmente, considerando o feedback dos usuários.

**Funcionamento**

- **M — Primeiro acionamento:** marca a posição inicial da seleção, correspondente à posição atual do áudio.
- **M — Segundo acionamento:** após o áudio avançar, marca a posição final da seleção.
- **M — Dois acionamentos consecutivos:** desfaz a seleção atual.
- Caso não exista uma seleção ativa quando o usuário solicitar seu cancelamento por meio de dois acionamentos da tecla M, o programa deverá apresentar um feedback falado informando que não há seleção ativa.

**Decisões de implementação (aprovadas em 25/12/2026)**

- **Tecla:** a marcação usa a tecla M no player, como nesta regra. O Shift + M citado no roadmap 1.3.0 não é usado.
- **Toque duplo:** dois toques em M com menos de 500 ms entre eles desfazem a seleção. A posição marcada é a do momento em que a tecla foi pressionada; o anúncio sai quando termina esse intervalo. Manter a tecla pressionada não conta como toque duplo.
- **Ordem:** se o fim for marcado antes do início, as posições são trocadas e o trecho é o mesmo.
- **Fim igual ao início:** é recusado com a fala "O fim da seleção precisa ser diferente do início."
- **Nova seleção:** com uma seleção completa, um novo toque simples em M descarta a seleção anterior e marca um novo início, com a fala "Nova seleção iniciada em *tempo*."
- **Seleção incompleta:** com só o início marcado, os efeitos e o Remover recusam a operação com a fala "A seleção está incompleta. No player, marque o fim do trecho com M ou desfaça a seleção pressionando M duas vezes."
- **Remover:** a opção "Entre o cursor e o ponto memorizado" foi substituída por "Remover a seleção" (letra E), que remove o trecho entre o início e o fim marcados.
- **Edições:** toda edição, efeito aplicado e desfazer apaga a seleção, como já acontecia com o ponto memorizado.
- **Falas:** "Início da seleção em *tempo*.", "Fim da seleção em *tempo*. Trecho de *duração* selecionado.", "Seleção desfeita." e "Não há seleção para desfazer.". Trechos com menos de 1 segundo são anunciados como "menos de 1 segundo".

**Critérios de aceitabilidade**

- O programa deverá permitir marcar a posição atual do áudio como posição inicial.
- O programa deverá permitir definir uma posição final após a posição inicial.
- O trecho compreendido entre as posições inicial e final deverá ser identificado como uma seleção.
- O programa deverá permitir desfazer uma seleção por meio de dois acionamentos consecutivos da tecla M.
- Caso não exista uma seleção ativa, o programa deverá informar verbalmente que não há seleção para desfazer.
- O sistema deverá permitir que a funcionalidade seja evoluída conforme o feedback dos usuários.

**Critérios de não aceitabilidade**

- O programa não deverá considerar uma seleção concluída sem que as posições inicial e final tenham sido definidas.
- O programa não deverá apresentar uma seleção incorreta ou diferente do intervalo delimitado pelo usuário.
- O programa não deverá informar que uma seleção foi desfeita quando não existir uma seleção ativa.
- O programa não deverá deixar de fornecer o feedback falado quando o usuário tentar desfazer uma seleção inexistente.

---

## RN02 — Equalização de graves e agudos

O Sound Mine deverá disponibilizar recursos para ajustar os níveis de graves e agudos dos arquivos de áudio.

Os dois efeitos pertencerão à mesma família, denominada **Equalização**.

**Atalhos**

- **G:** acessa o ajuste de graves.
- **H:** acessa o ajuste de agudos.

**Funcionamento**

Cada ajuste deverá permitir a configuração de valores entre **-20 dB e +20 dB**, respeitando os seguintes parâmetros:

- **0 dB:** valor padrão, sem alteração no ajuste correspondente.
- **+1 dB a +20 dB:** aumenta a intensidade do efeito.
- **-1 dB a -20 dB:** reduz a intensidade do efeito.

Deverá ser disponibilizado um controle deslizante (*slider*) para que o usuário possa modificar o valor de cada ajuste.

O processamento deverá preservar a qualidade do áudio, evitando distorções decorrentes da aplicação da equalização.

**Decisões de implementação (aprovadas em 25/12/2026)**

- **Famílias:** Equalização é o nome do grupo. Para a compatibilidade entre efeitos (RN14 e RN15 do sistema de efeitos), Graves e Agudos têm cada um a sua família. Assim, os dois podem ser aplicados no mesmo áudio. Aplicar novamente o mesmo ajuste em um trecho que já o tenha, no todo ou em parte, é recusado como aplicação repetida (RN15); para mudar o valor, o usuário desfaz a modificação e aplica de novo. Com isso, o mesmo ajuste nunca se acumula, e o teto de -20 dB a +20 dB é respeitado.
- **Frequências:** os graves são ajustados abaixo de 100 Hz e os agudos acima de 3000 Hz, com filtros de prateleira (shelving), os mesmos do SoX e do FFmpeg.
- **Clipping:** quando o reforço levaria o pico acima do limite digital, o trecho processado é normalizado, conforme a RN17 do sistema de efeitos. O ajuste não é recusado. Por isso, com reforço alto, o trecho pode soar mais baixo que o restante do áudio.
- **Bordas:** quando o ajuste é aplicado a um trecho selecionado, há uma transição curta (15 ms) dentro do trecho, nas duas bordas, para evitar estalos.
- **0 dB:** ao escolher Ouvir prévia com 0 dB, o programa informa "Com 0 dB o áudio não é alterado. Escolha um valor diferente de zero." e permite escolher outro valor.
- **Controle:** o valor começa em 0 dB e vai de -20 dB a +20 dB. As setas para cima e para a direita sobem 1 dB, e as setas para baixo e para a esquerda descem 1 dB. Page Up e Page Down mudam 5 dB, e Home e End vão a -20 dB e a +20 dB. O próprio Sound Mine anuncia o valor, com o sinal, por exemplo "+6 dB" e "-6 dB"; o controle deslizante nativo do Windows não é usado, porque o NVDA o anuncia em porcentagem, de 0 a 100. No limite, uma nova tecla repete o valor, sem ultrapassá-lo. A digitação de valores negativos não está disponível nesta versão.
- **Atalhos:** G e H ficam no menu de efeitos (tecla E no menu de edição), como os demais efeitos.

**Critérios de aceitabilidade**

- O programa deverá disponibilizar os ajustes de graves e agudos.
- O atalho G deverá permitir acessar o ajuste de graves.
- O atalho H deverá permitir acessar o ajuste de agudos.
- Ambos os ajustes deverão permitir valores entre -20 dB e +20 dB.
- O valor inicial de cada ajuste deverá ser 0 dB.
- O controle deslizante deverá permitir aumentar e diminuir o valor do ajuste.
- O controle deverá permitir identificar o valor selecionado em decibéis (dB).
- O controle deslizante deverá ser acessível por teclado e compatível com leitores de tela.
- O processamento deverá preservar a qualidade do áudio e evitar distorções decorrentes da equalização.

**Critérios de não aceitabilidade**

- O programa não deverá permitir valores inferiores a -20 dB ou superiores a +20 dB.
- O programa não deverá aplicar alterações quando o valor do ajuste estiver definido em 0 dB.
- Os atalhos G e H não deverão executar o ajuste de efeito diferente daquele correspondente.
- O controle deslizante não deverá permitir valores fora dos limites estabelecidos.
- O programa não deverá apresentar ao usuário um valor diferente daquele efetivamente aplicado.
- O processamento não deverá introduzir clipping ou distorções evitáveis no áudio.

---
