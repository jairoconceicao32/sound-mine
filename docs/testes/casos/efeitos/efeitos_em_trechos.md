# Efeitos em trechos diferentes

Regras: RN14, RN15 e RN16 de `docs/regras_negocio_efeitos.md`.

Pré-condições: abrir no editor um áudio com pelo menos um minuto e manter o NVDA ligado. No player, `M` marca o início e o fim do trecho.

1. **Outro trecho:** aplicar o Eco de 10 a 20 segundos e depois de 30 a 40 segundos. Os dois trechos devem ficar com eco, e o restante, sem alteração.
2. **Mesmo trecho:** marcar de 15 a 25 segundos e aplicar o Eco. O programa deve recusar e orientar a desfazer.
3. **Super eco em outro trecho:** marcar de 45 a 50 segundos e aplicar o Super eco. Ele deve ser aplicado sem pergunta de substituição.
4. **Áudio inteiro, cancelar:** sem seleção, escolher o Eco. O programa deve avisar que as alterações serão perdidas, com Cancelar selecionada. `Esc` deve manter o áudio como está.
5. **Áudio inteiro, desfazer:** repetir o passo 4 e escolher Desfazer. A última versão salva deve ser recuperada. Escolher o Eco de novo deve abrir a prévia do áudio inteiro.
6. **Efeito salvo:** aplicar o Eco em um trecho, salvar e tentar aplicá-lo no mesmo trecho. O programa deve informar que o efeito está na última versão salva e não pode ser desfeito.
7. **Remoção:** aplicar o Eco em um trecho, remover esse trecho e aplicar o Eco no áudio inteiro. A prévia deve abrir sem aviso, se não houver Eco na última versão salva.

Repetir os passos 1 e 2 com Reverberação, Graves e Agudos.
