# CT04 - Fade Out do áudio em edição

**## 1. Objetivo:**

Verificar se o efeito Fade Out é aplicado corretamente ao áudio, garantindo que a diminuição gradual do volume ocorra no final, conforme a quantidade de segundos definida pelo usuário.

**## 2. Pré-requisitos:**

- Estar com o Sound Mine aberto;
- Possuir um arquivo de áudio válido carregado no editor;
- Ter acesso ao menu de efeitos.

**## 3. Passos para a reprodução:**

1. Abrir o Sound Mine;
2. Carregar um arquivo de áudio válido;
3. Acessar o menu de efeitos;
4. Localizar o efeito de Fade Out utilizando a tecla O ou as setas do teclado;
5. Definir a duração do efeito entre 1 e 60 segundos;
6. Verificar a prévia do efeito;
7. Aplicar o efeito ou cancelar a operação.

**## 4. Comportamento esperado:**

- O áudio deve manter o volume original até o início do efeito, diminuindo gradativamente até o final, conforme a duração definida pelo usuário;
- A duração do efeito não pode ser inferior a 1 segundo nem superior a 60 segundos;
- A prévia deve permitir avaliar o resultado antes da aplicação;
- Ao confirmar, o efeito deve ser aplicado ao áudio em edição;
- Ao cancelar, o áudio original deve permanecer inalterado;
- O áudio resultante deve continuar reproduzível, finalizando com o volume reduzido gradativamente até o silêncio.

**## 5. Status do teste:**

Executado.

**## 6. Ambiente testado:**

- Windows.

**## 7. Observações:**

O teste foi executado e validado com sucesso. Foi confirmado que o áudio mantém o volume original até o início do efeito e apresenta uma diminuição gradual até atingir o silêncio, respeitando os limites de duração definidos pelo usuário e os critérios estabelecidos pelas regras de negócio do Sound Mine.