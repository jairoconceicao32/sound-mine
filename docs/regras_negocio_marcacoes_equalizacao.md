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
