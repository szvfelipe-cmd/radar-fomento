# Radar de Fomento: especificação do projeto

> Este arquivo é lido automaticamente pelo Claude Code no início de cada sessão.

## Situação atual
- [x] CLAUDE.md criado
- [ ] Plano aprovado pelo usuário
- [ ] FINEP: investigar o site e escrever a captura (sem IA)
- [ ] EMBRAPII, BNDES, CNPq, FAPESB (uma por vez)
- [ ] Classificação com IA (o usuário vai configurar a chave do Gemini no computador dele; não pedir antes disso)
- [ ] Painel, agendamento semanal e alerta de falha
- [ ] Script da edição quinzenal

Atualize esta lista ao concluir cada etapa.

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
- status: aberto | encerrado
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

## Ajustes propostos pelo Claude (AGUARDANDO aprovação do usuário)
Não fazem parte da especificação original. Só aplicar depois do ok.
1. Curadoria em arquivo separado (`curadoria.csv`), que a captura lê mas nunca sobrescreve. O CSV exportado é regravado a cada captura e apagaria as edições manuais.
2. Guardar também `id_fonte` (o número interno do edital no site de origem, quando existir) e reconhecer o edital primeiro por ele. Se o órgão corrigir o título, a chave por título criaria uma duplicata.
3. Calcular "aberto/encerrado" e "fecha em breve" no painel, na hora da visita, a partir do prazo. A captura é semanal e o status gravado pode ficar velho.
4. Tratar como falha uma fonte que devolve zero editais ou queda brusca. Uma fonte com erro não impede as outras de rodar nem apaga os dados anteriores dela.
