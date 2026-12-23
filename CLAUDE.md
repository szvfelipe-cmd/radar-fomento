# Radar de Fomento: especificação do projeto

> Este arquivo é lido automaticamente pelo Claude Code no início de cada sessão.

## Regra número 1: confiabilidade
O usuário pediu: não perder nenhuma informação e não trazer informação que não existe. Vale para todo o projeto.
- **Não inventar:** campo sem confirmação na fonte fica vazio. Status sem prazo conhecido é "a confirmar". Nunca preencher por suposição.
- **Poder conferir:** `prazo_origem` guarda de onde saiu o prazo. Dúvidas aparecem em `conferir`.
- **Não perder:** comparar o total capturado com o total da fonte. Edital que some do site fica guardado, com `sumiu_em`. Captura incompleta é falha, nunca sucesso parcial.
- **IA (quando chegar):** só pode usar o texto do edital. Valor e outros dados concretos precisam vir com o trecho do texto que os comprova, e o código confere se o trecho existe. Sem trecho, o campo fica vazio.
- **Antes de entregar uma fonte:** conferir todos os registros guardados contra as páginas oficiais, por um caminho diferente do conector.

## Situação atual
Ordem aprovada pelo usuário em 23/12/2026:
- [x] Plano revisado aprovado
- [x] 1. FINEP: captura sem IA
- [x] 2. Agendamento no GitHub Actions: testado em 23/12/2026, a FINEP aceita os servidores do GitHub. Aviso de falha por e-mail ligado pelo usuário
- [x] 3. EMBRAPII: captura sem IA
- [ ] 4. Classificação com IA (o usuário configura a chave do Gemini no computador dele; não pedir antes disso)
- [x] 5. Curadoria em arquivo separado e gerador do rascunho do LinkedIn (falta o usuário escolher os destaques da primeira edição)
- [ ] 6. Painel público
- [x] 7a. FAPESB: captura sem IA (adiantada a pedido do usuário)
- [x] 7b. Crédito: 22 linhas da FINEP e do BNDES, em categoria separada
- [x] 7c. SENAI: captura sem IA
- [x] 7d. CNPq: captura sem IA
- [x] 7d-2. Selo de confiança do prazo (pedido do usuário: não ter de checar tudo à mão, gastando poucos tokens)
- [x] 7e. Banco do Nordeste: editais do Fundeci (sem IA) e 6 linhas do FNE no crédito
- [ ] 7f. Painel: `index.html` já na `main`. Falta o usuário ligar o GitHub Pages. Desenbahia fica para depois (exige liberar o site)

Atualize esta lista ao concluir cada etapa.

## Decisões aprovadas (valem mais que a especificação abaixo quando houver conflito)
1. Curadoria em `dados/curadoria.csv`, que a captura lê mas nunca sobrescreve. Edições feitas no `editais.csv` se perdem na próxima captura.
2. O edital é reconhecido primeiro por `id_fonte` (número no site de origem) e só depois pela chave.
3. O painel calcula "aberto/encerrado" e "fecha em breve" na hora da visita, a partir do prazo.
4. Zero editais ou queda de mais da metade conta como falha. Uma fonte com erro não para as outras nem apaga dados.
5. IA em uma etapa só, no lugar da triagem em 2 etapas. O plano gratuito limita o número de chamadas.
6. Na edição do LinkedIn, "fecha em breve" usa 30 dias. No painel, 15.
7. Mudanças de prazo ficam em `historico_prazo`. Prorrogação é notícia.
8. Campo `revisado` e aviso no painel de que o resumo foi feito por IA.
9. Antes de escrever cada conector, avaliar: BNDES (uma lista manual pode bastar), CNPq (muita bolsa acadêmica), EMBRAPII (chamadas podem ser para credenciar unidades, não para empresas).
10. Captura 2 vezes por semana (segunda e quinta, 6h17), no lugar de 1. A captura não usa IA nem gasta tokens. Arquivo: `.github/workflows/captura.yml`.
11. Crédito é uma categoria separada dos editais, com aba própria no painel. Não guarda taxa de juros. Na edição do LinkedIn, só entra quando houver novidade ou em edição especial. Chamadas do BNDES para gestores de fundos ficam de fora.

## Selo de confiança (`radar/confianca.py`)
- Roda depois da captura, sem IA. Procura o prazo de cada edital aberto num segundo documento oficial e grava `confianca`: "confirmado", "uma fonte só" ou "conferir", com a frase que prova em `confianca_prova`.
- A data só conta se vier logo depois de algo como "envio da proposta". A mesma data pode estar no PDF por outro motivo (aconteceu no regulamento do SENAI). O lugar de onde o conector tirou o prazo não serve de segunda prova.
- Data que vem depois de "após" não prova prazo (caso real: Marie Curie/FAPESB, corrigido em 23/12/2026).
- Também grava `hora_limite`, `etapas_anteriores` e `alerta`. Caso real: na Proninc 2026 (prazo 14/01/2027), o cadastro obrigatório venceu em 17/11/2026.
- Chamada sem prazo: "Resultado final/preliminar" publicado, ou envio vencido há mais de 180 dias no edital, prova que fechou (`encerrado_prova`).
- `radar/conferidos.json`: conclusões feitas à mão sobre chamadas antigas sem prazo. Valem até o texto da fonte mudar (`hash_texto`). O painel não deve mostrar registros com `conferido`.
- `dados/para_conferir.md`: a lista curta do que o usuário precisa olhar.
- FINEP: a lista de documentos só aparece na página montada por JavaScript. Abrimos com o Chrome sem tela (já vem no GitHub). A consulta direta aos documentos responde 403 a anônimos, e a página usa uma credencial interna: não usar nem a credencial nem atalhos da API.
- O selo garante o prazo, não o resto do edital.

## Crédito (`radar/credito.py`)
- A lista é mantida à mão em `radar/linhas_credito.json`. O robô não descobre linhas novas: rever a lista a cada 3 meses.
- Cada linha tem `provas`: frases copiadas da página oficial. O robô confere 2 vezes por semana se elas continuam lá. Se uma sumir, a linha vai para `conferir` e o GitHub avisa por e-mail até a lista ser corrigida.
- Ao mudar um dado da lista, trocar também a prova.
- `alerta_ate`: quando a data passa, o alerta sai do ar e a linha pede conferência. O aviso da taxa TR do Mais Inovação vence em 31/12/2026: **esperar esse e-mail no início de janeiro** e reler a página do programa.
- `temas` vazio na lista de crédito significa que a linha serve a qualquer tema.
- Resultado: `dados/credito.json` e `dados/credito.csv`.

## Como rodar
- Instalar: `pip install -r requirements.txt`
- Capturar tudo: `python -m radar.capturar` (ou só uma fonte: `python -m radar.capturar finep`)
- Dar o selo de confiança: `python -m radar.confianca`
- Conferir o crédito: `python -m radar.credito`
- Testes: `python -m unittest discover tests`

## Organização do código
- `radar/conectores/`: um arquivo por fonte, com `ORGAO` e `capturar()`. É encontrado automaticamente.
- Um conector pode ter uma lista `REVISAR`: motivos para uma pessoa olhar. A captura salva os dados e avisa por e-mail.
- `radar/modelo.py`: campos do registro e regra de status.
- `radar/deduplicar.py`: junta o novo com o guardado.
- `radar/armazenamento.py`: lê e grava `dados/`.
- `dados/editais.json` (principal), `editais.csv` (planilha), `textos.json` (texto completo, para a IA), `estado.json` (saúde de cada fonte).
- Campo vazio (`null`) significa "ainda não sabemos". Editais encerrados publicados há mais de 2 anos não entram.

## Painel (`index.html`)
- Página única, sem instalação. No GitHub Pages (ramo `main`, pasta raiz), lê os dados de `raw.githubusercontent.com`: os commits do robô não disparam nova publicação do Pages, mas assim os dados chegam ao painel do mesmo jeito.
- Aberto, encerrado e "fecha em 15 dias" são calculados na hora da visita, no horário de Brasília.
- Avisa quando uma fonte fica mais de 8 dias sem captura. Esconde os registros com `conferido`.
- Botão "Sugerir um edital": escondido até preencher `FORMULARIO` com o link do Google Forms.
- Filtros de tema, tipo de apoio e "indústria" nos editais só entram depois da IA (hoje esses campos estão vazios).
- Ver no computador: `python -m http.server` e abrir http://localhost:8000

## Curadoria e edição do LinkedIn
- `python -m radar.curadoria`: acrescenta os abertos que faltam em `dados/curadoria.csv`. Rodar à mão, nunca no robô, para não conflitar com o que o usuário edita. O usuário também pode ditar as escolhas na conversa.
- Só o usuário decide `destaque`. Sugerir, mas não marcar sem o ok.
- Célula vazia = sem opinião. Para desfazer um "sim", escrever "não": apagar não desfaz.
- Erro na curadoria não impede a captura, mas ela termina com falha e o GitHub avisa.
- `python -m radar.edicao`: gera `edicoes/AAAA-MM-DD.md` e não substitui arquivo existente.

## O que descobrimos da FINEP
- Paginar até `lastPage`: são 481 chamadas, mais do que cabe numa página de 250.
- `situacao` = "aberta" não é confiável. Das 26 "abertas" guardadas em 23/12/2026, só 4 ainda recebiam propostas. O prazo decide.
- A hora do prazo vem marcada como UTC, mas já é horário de Brasília. Não converter.
- Sem prazo e sem fluxo contínuo: status "a confirmar".
- Página pública: `https://www.finep.gov.br/e/chamada-publica/222684/{id}`.
- `regiao` é quase sempre "Todo Brasil", mesmo em chamada regional. Por isso "Todo Brasil" não é gravado. A IA deve definir abrangência e `regiao_nordeste` pelo texto.
- Há prazos intermediários só no texto (ex.: cadastro prévio).
- As linhas permanentes de crédito não estão na API. Ficam em https://www.finep.gov.br/financiamento-via-credito. Entraram na categoria Crédito.

## O que descobrimos da EMBRAPII (conector em `radar/conectores/embrapii.py`)
- Lista: usar https://embrapii.org.br/chamadas_publicas-sitemap.xml (36 chamadas). A página /transparencia/ mostra só 34 delas. O conector soma as duas listas.
- As chamadas não estão na API do WordPress. Ler a página HTML de cada uma: título no `h1`, texto em `div.chamadas-publicas-content`, publicação em `datePublished`.
- O seletor também aparece no CSS da página. Buscar a `div`, não o nome solto.
- Prazo: tabela "Cronograma", primeira linha de submissão ou envio (etapa 1). Há datas 05/03/2027, "12 de fevereiro 2027" e intervalos (vale a data final).
- As chamadas de 2016 a 2022 foram todas republicadas no site em 10/2024: não usar essa data como publicação real. Muitas têm "RESULTADO FINAL" no título.
- Dois tipos: credenciamento (público ICT) e projetos com empresas, como as "Chamadas Internas" Petrobras e GIZ, em que a Unidade Embrapii submete junto com empresas.

## O que descobrimos da FAPESB (investigado em 23/12/2026; conector em `radar/conectores/fapesb.py`)
- O site mudou para https://www.ba.gov.br/fapesb (o endereço antigo redireciona). O ambiente da nuvem precisa liberar `www.ba.gov.br`.
- Lista: API https://www.ba.gov.br/fapesb/jsonapi/node/edital (`page[limit]=50`, `page[offset]`). São 571 editais públicos. O `count` (635) inclui não publicados, que a API não entrega: não usar como total esperado.
- **Não usar a lista paginada do site** (/fapesb/editais): ela repete itens entre páginas e esconde outros (571 linhas, 483 endereços diferentes).
- A API não traz o título. Pegar em `/fapesb/node/{nid}`: o redirecionamento dá o link público (trocar http por https) e o título está em `h1.field--name-title`.
- **`end_date` NÃO é o prazo de inscrição.** É o fim de todo o processo (ex.: nid 19660, propostas até 05/04/2024 e end_date 06/09/2024). Só 35 dos 571 têm esse campo.
- `edital_status` "Abertos" não é confiável: dos 7 "Abertos", só 2 recebem propostas (nid 23050 e 23607). Quatro têm resultados publicados e um (23110) venceu em 03/09/2026.
- Prazo: ler no texto da página (`body`). Quando não está lá, está no PDF do edital, e as erratas mudam a data (já houve edital com 12 erratas). Na errata vale a data depois de "Leia-se", nunca a de "Onde se lê".
- Pode haver dois prazos: preencher o formulário e, dias depois, enviar os documentos. Vale o primeiro.
- Só entram editais criados desde 01/12/2024 ou ainda marcados como "Abertos". Os PDFs só são lidos nos "Abertos".
- Página e PDF discordam sobre estar aberto: fica "a confirmar". Prazo de segunda fase não conta.
- Resultado publicado na página é sinal de que as inscrições acabaram.
- Perfil: muita bolsa e apoio acadêmico. Editais para empresas existem (Centelha, subvenção), mas são minoria.

## O que descobrimos do BNDES (investigado em 23/12/2026; as linhas de crédito estão em `radar/linhas_credito.json`)
- Não achamos um índice único nem API com as linhas atuais. A página "Financiamentos" monta a lista por JavaScript. A planilha de dados abertos (`politicas-operacionais`) está parada desde 07/10/2025: não usar.
- Endereço das páginas: `https://www.bndes.gov.br/wps/portal/site/home?1dmy&urile=wcm%3apath%3a%2Fbndes_institucional%2Fhome%2F` + caminho codificado.
- **Página inexistente devolve código 200 com a página inicial.** Conferir sempre o título; o da inicial é "BNDES - O banco nacional do desenvolvimento".
- O site é lento e trava com acessos simultâneos. Acessar uma página por vez, com pausa.
- Chamadas para fundos: índice em `mercado-de-capitais/fundos-de-investimentos/chamadas-publicas-para-fundos`, com "em andamento" e "encerradas". "Em andamento" não é confiável: as duas de 2026 já têm resultado. São para gestores de fundos, não para empresas.
- FIP Conexões Startups e FIP IA também estão na FINEP: é a mesma chamada em duas fontes.
- Linhas permanentes de interesse: `financiamentos/linhas-programas-fundos/` → `programa-bndes-mais-inovacao` (5 sublinhas), `fundo-clima/fundo-clima` (9 sublinhas), `bndes-funtec` (só cita parcerias em andamento, não um canal aberto).
- Mais Inovação: a página avisa que pedidos com a taxa TR precisam ser aprovados até 31/12/2026 e que pode não haver recurso para todos. Rever a página em janeiro.
- BNDES Garagem: a página da chamada ainda é a do ciclo 2024.
- Chamada Rio Doce Participativo: prazo prorrogado para 29/01/2027. Tema social/territorial, fora do foco industrial.
- Notícias em https://agenciadenoticias.bndes.gov.br/ (sem RSS no endereço testado) podem servir de alerta para chamadas novas.

## O que descobrimos do SENAI (investigado em 23/12/2026; conector em `radar/conectores/senai.py`)
- Tudo fica na "Plataforma Inovação para a Indústria": https://www.portaldaindustria.com.br/canais/plataforma-inovacao-para-industria/ (cerca de 25 categorias, uma página cada, em `categoria/{nome}/`). Não achamos API. O `robots.txt` permite essas páginas.
- **O portal é instável:** em 23/12/2026 ele caiu em ondas de vários minutos (travava ou devolvia 502, até no `robots.txt`), visto do GitHub e da nuvem. Não parece bloqueio: as mesmas páginas abriam em 1 a 5 segundos entre uma onda e outra. O conector lê uma página por vez, com até 6 tentativas e pausas crescentes, e limite total de 14 minutos. Não insistir depressa.
- Há dois formatos de chamada:
  1. Cartões nas páginas: `#chamadas-aberta .card-chamada` e `#chamadas-encerradas .card-chamada`, com lançamento, inscrições (início e fim), título e link. Cerca de 95 cartões, quase todos antigos.
  2. Categorias só com cronograma no Regulamento Geral (PDF): Smart Factory, MOVER, Saúde Conectada. A data está no PDF, às vezes também na página.
- **A aba "Chamadas abertas" não é confiável.** Fora dos Habitats, as 7 "abertas" não têm prazo futuro (6 vencidas e 1 sem data).
- "Permanente" e "Indeterminado" aparecem nos Habitats (17 cartões, um por unidade). São oferta de parceria, não edital com dinheiro. Bahia: http://www.cimatecstartups.com.br
- O Regulamento Geral muda no meio do ano e o endereço do PDF muda junto. Pegar sempre o link "Acesse o Regulamento Geral" da página. A errata pode adiar prazos (Autopeças foi de 23/10 para 27/11/2026).
- Página e regulamento podem divergir em dias (Smart Factory FINEP, 2º período: 23/11 na página, 20/11 no PDF).
- **"Enquanto houver recursos" exige ler o PDF de resultado**, que traz o saldo. MOVER Aliança Startups: saldo zero em 20/08/2026. MOVER Hands-on: tudo usado. MOVER Aliança Industrial: sobraram R$ 554.955,40 em 20/08/2026.
- Aberta em 23/12/2026: **Smart Factory FINEP/2026**, 3º período até 22/01/2027 às 18h, e 4º até 26/02/2027 se sobrar recurso. Saldo após o 2º período: R$ 38.013.272,53 menos R$ 21.409.961,76 = R$ 16,6 milhões. Projeto de até R$ 800 mil, com até 70% financiado. Quem propõe é a empresa que fornece a solução 4.0, em aliança; a solução é testada em MPMEs industriais.
- As categorias sem cartões ficam em `radar/senai_regulamento.json`, mantido à mão: chamadas da edição 2026 com `provas` e, para todas, o nome do regulamento atual. `resultado` é o último PDF de resultado já lido.
- **Revisão:** regulamento novo, resultado novo, categoria nova ou prova que sumiu vão para `REVISAR`. Os dados são salvos, mas a captura termina com falha e o GitHub manda e-mail até a lista ser atualizada. Esperado em 05/02/2027 (resultado do 3º período da Smart Factory FINEP).
- Edições de 2025 e anteriores das categorias sem cartões não entraram (já encerradas). Aliança Industrial (qualquer setor): encerrada em 20/05/2025 com saldo de R$ 3.595,00; ver se reabre em 2027.
- Habitats de Inovação ficam de fora dos editais.
- É a mesma verba da FINEP (FNDCT). Em 23/12/2026 a chamada não aparecia na fonte FINEP.
- Achado extra: a SECTI da Bahia tem editais próprios (https://www.ba.gov.br/secti/editais), como o INOVATEC 001/2026, já com resultados publicados. Candidata a fonte.

## O que descobrimos do CNPq (investigado em 23/12/2026; conector em `radar/conectores/cnpq.py`)
- O site fica em https://www.gov.br/cnpq/pt-br/chamadas. O endereço cnpq.br só redireciona. A API do gov.br (Plone) responde 401: ler o HTML.
- Três listas: `abertas-para-submissao`, `analise-em-andamento` e `resultados-publicados` (esta paginada com `?b_start:int=20`, com centenas de chamadas antigas). Cada item fica em `#content-core .item`, com título em `h2.headline a` e "Inscrições: dd/mm/aaaa a dd/mm/aaaa". A data pode ter espaço no meio ("21 /12/2026") ou ano com 2 dígitos.
- **A lista de resultados é instável:** a ordem muda entre as páginas, itens se repetem e outros somem (988 linhas, cerca de 930 endereços, e o conjunto muda a cada leitura). O conector soma: as três listas inteiras, a busca pelo número (`chamadas-AAAA/chamada-no-NN-AAAA`, ano atual e anterior) e as chamadas já guardadas.
- Número que não existe devolve 404 (2025) ou código 200 com o título "Conteúdo Restrito" (2026). Em 23/12/2026, não abriam os números 04, 10, 26 e 28 de 2026.
- Há rascunhos em `chamadas-para-testes`: ignorar.
- "Publicado em" muitas vezes é a data da republicação. Só é gravado quando fica até 7 dias depois do início das inscrições.
- Entram as chamadas do ano atual, do anterior e as que receberam propostas há menos de 2 anos.
- A hora-limite só está no PDF; quem a lê é o selo de confiança. Quase sempre é 23h59, mas a CT-HIDRO 27/2026 fecha às 18h30.
- Prazo: usar o da página da chamada. As notícias e os PDFs guardam o prazo antigo depois de uma prorrogação (ex.: CT-HIDRO 27/2026, notícia até 15/01 e página até 03/03/2027).
- Doze abertas em 23/12/2026, todas com prazo futuro. Só a 39/2026 (MAI/DAI Embrapii, até 12/02/2027) exige empresa parceira; quem propõe é o coordenador da Unidade Embrapii. O resto é pesquisa acadêmica ou bolsa.

## O que descobrimos do Banco do Nordeste (investigado em 23/12/2026; conector em `radar/conectores/bnb.py`)
- Editais: https://www.bnb.gov.br/fundeci/editais, página HTML única com 15 editais e a etiqueta "Inscrições Abertas", "Inscrições Encerradas" ou "Concluído".
- A página do edital só abre os arquivos com `assetEntryId` no endereço. Sem ele, abre vazia, com código 200.
- O prazo só existe no quadro de prazos do PDF. Por isso o selo fica em "uma fonte só".
- Há uma etapa antes: cadastro das entidades no Sistema Convênios Web (01/2026: cadastro até 05/02/2027, projetos até 26/02/2027).
- O Fundeci 01/2026 é para instituições sem fins lucrativos, não para empresas. Já houve editais de subvenção a empresas (último em 2021).
- Entram os editais do ano atual e do anterior.
- Linhas do FNE: páginas `bnb.gov.br/fne-...`, conferidas pelas provas do crédito. O FNE Industrial cita pesquisa mineral.

## Quem sou eu
Sou engenheiro químico e trabalho com inovação na indústria. Não sou programador. Explique cada passo como se eu fosse iniciante, e me diga sempre o que eu devo fazer do meu lado (criar conta, colar chave, clicar em algo). Use frases curtas e diretas, em português.

## O projeto
Quero criar o "Radar de Fomento", um projeto pessoal meu. Ele vai:
1. Capturar automaticamente editais e linhas de fomento à inovação no Brasil.
2. Classificar, eliminar duplicatas e guardar os dados.
3. Publicar tudo num painel web público.

A cada 15 dias, uso esses dados para publicar uma edição no LinkedIn.

Recorte editorial:
- Base nacional: cobrir as principais fontes do país.
- Lente "indústria": destacar o que serve à indústria pesada, mineração e transição energética.
- Lente "Bahia/Nordeste": destacar oportunidades da região.

## Regras do projeto
- Projeto 100% pessoal. Contas e chaves pessoais. Apenas dados públicos.
- Custo zero.
- Nunca escreva chaves ou senhas no código. Use arquivo .env local (fora do Git) e GitHub Secrets.
- Antes de codificar, me mostre o plano e espere minha aprovação.
- Trabalhe uma fonte por vez: capturar, testar, me mostrar o resultado, só então seguir.
- Cada fonte deve ser um módulo independente (um "conector"), para eu poder adicionar novas fontes sem mexer no resto.
- Seja crítico: se alguma decisão abaixo não for a melhor rota, me diga e explique o porquê antes de seguir.

## Arquitetura
- Linguagem: Python.
- Agendamento: GitHub Actions, rodando a captura 1 vez por semana.
- Dados: arquivo JSON no repositório como fonte principal, mais um CSV exportado para eu fazer curadoria em planilha.
- Painel: página web simples e leve, publicada no GitHub Pages, boa no celular, lendo o JSON.
  - Filtros: fonte, tema, tipo de apoio, modalidade, região, origem, status e prazo.
  - Destaque visual para "fecha em breve" (próximos 15 dias).
  - Botão "Sugerir um edital" que leva para um Google Forms (eu crio o formulário e te passo o link).
- Alerta: se a captura semanal falhar, me avisar por e-mail (notificação do GitHub Actions).

## Classificação com IA
API do Google Gemini, modelo Flash-Lite, na camada gratuita. Regras de economia:
1. Deduplicar ANTES de chamar a IA. Só editais novos ou com texto alterado (comparar por hash) vão para a IA.
2. Campos que já vêm prontos da fonte (prazo, status, título) não passam pela IA.
3. Triagem em 2 etapas: (a) leitura curta (título + início do texto) para decidir se está no recorte; (b) leitura completa e resumo só para os aprovados.
4. Enviar à IA só o trecho útil do texto, com limite de tamanho.
5. Usar saída estruturada (JSON schema) para evitar erros de formato.
6. Pausa entre chamadas e novas tentativas em caso de erro 503 ou limite de cota (o plano gratuito tem limite de requisições por minuto).
7. Deixar a classificação num módulo separado, para eu poder trocar de IA no futuro sem mexer no resto.
8. O resumo deve ser sempre em português, mesmo quando o edital estiver em outro idioma.

## Campos de cada registro
- chave (para deduplicação)
- orgao
- codigo_edital
- titulo
- resumo (2 a 3 frases, linguagem simples, em português)
- tema (lista abaixo, pode ter mais de um)
- tipo_apoio: subvenção | financiamento reembolsável | bolsa/RH | incentivo fiscal | prêmio/aceleração | outro
- modalidade: chamada com prazo | fluxo contínuo
- publico: empresa | ICT | startup | consórcio/rede | outro
- abrangencia: nacional ou UF
- origem: nacional | internacional
- financiador_pais (quando internacional)
- moeda (BRL, USD, EUR...)
- exige_parceiro_estrangeiro (verdadeiro/falso)
- valor (quando houver)
- data_publicacao
- prazo
- status: aberto | encerrado | a confirmar (acrescentado pela regra número 1)
- link_publico (página oficial para humanos, nunca endereço de API)
- foco_industria (verdadeiro/falso)
- regiao_nordeste (verdadeiro/falso)
- data_captura

## Temas
1. Transição energética e descarbonização
2. Mineração e minerais críticos
3. Metalurgia e materiais
4. Indústria 4.0, digital e IA
5. Eficiência energética e operacional
6. Economia circular, coprodutos e resíduos
7. Água e meio ambiente
8. Outros (fora do foco industrial)

## Deduplicação
1. Chave principal: ORGAO + codigo_edital + título completo (sem cortar o título).
2. Normalizar URLs: remover parâmetros de rastreamento (utm etc.).
3. Comparação de similaridade entre títulos para pegar duplicatas que escaparam.

Atenção: o mesmo número de edital pode se repetir entre órgãos diferentes e entre tipos de chamada do mesmo órgão.

## Fontes
- Fase 1 (MVP): FINEP, EMBRAPII, BNDES, CNPq, FAPESB.
- Fase 2: SENAI (editais de inovação), ANEEL (P&D), ANP (PD&I), BNB/FNE, SUDENE/FDNE, MCTI.
- Fase 3 (futuro): fontes internacionais que financiam projetos no Brasil (bancos multilaterais, agências de cooperação, chamadas bilaterais). Deixe a estrutura preparada para isso.

Para cada fonte, primeiro investigue o site e me diga a melhor forma de capturar (API, página HTML ou outra), antes de escrever o código.
Ao investigar páginas, salve o conteúdo em arquivo e analise lá, sem colar páginas inteiras na conversa.

## O que já sei de uma versão anterior (feita em n8n)
- FINEP tem API JSON pública:
  https://www.finep.gov.br/o/c/chamadapublicas?sort=dataDePublicacao:desc&search=&page=1&pageSize=250
  Campos úteis: titulo, descricaoRawText, situacao.key ("aberta"/"encerrada"), prazoProposto.
  Use o prazo da API, não peça para a IA extrair (a IA errava as datas).
  O link precisa ser a página pública da chamada, não o endereço da API.
- EMBRAPII: usar https://embrapii.org.br/transparencia/ (a página /chamadas-publicas/ é renderizada por JavaScript).
  Seletor da lista: a.title-single-item-listagem. Seletor do texto de cada chamada: div.chamadas-publicas-content.
- O Gemini às vezes retorna erro 503 por alta demanda. O Flash-Lite foi mais estável.

## Entrega extra (depois do MVP funcionando)
Um script que gera o rascunho da edição quinzenal em Markdown:
- até 5 destaques com foco_industria
- lista "fecha em breve"
- seção Bahia/Nordeste
- espaço em branco para eu escrever a leitura estratégica
