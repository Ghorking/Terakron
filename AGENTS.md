# Controle Financeiro — instruções específicas do projeto

## Limite de uso — regra de ouro vigente em 19/11/2026
Por determinação expressa do usuário, limitar o consumo normal a **10 pontos percentuais do limite semanal por dia**, totalizando até **70% em sete dias**, e preservar **30% como reserva para necessidades excepcionais**, inclusive durante os dias da semana. São 10% da franquia semanal total, não 10% do saldo restante. O dia segue America/Sao_Paulo; o ciclo semanal segue o reset informado pela plataforma. O consumo é compartilhado pela conta e não pode ser atribuído com precisão só a este projeto.

Consultar o uso no início de trabalho prolongado e em marcos relevantes; registrar por data e reset semanal a leitura inicial, a última leitura e o consumo diário observado. Não zerar o consumo acumulado ao retomar outro chat ou projeto no mesmo dia. Se faltar histórico ou a plataforma não expuser o limite necessário, informar a limitação; não inventar saldo nem prometer selecionar uma franquia. Não comprar resets ou criar automações recorrentes sem pedido específico.

Ao se aproximar da cota diária, encerrar novas alterações funcionais e preparar a versão de homologação: consolidar o lote, concluir as verificações possíveis dentro da cota, atualizar gestão/roteiro, preservar candidato e backups, preparar pacote identificado por versão/manifesto/SHA-256 e informar próximos passos. Ao atingir a cota, parar o desenvolvimento e preservar o estado. Não consumir automaticamente a reserva para terminar testes ou empacotamento e não declarar pronto um candidato com validações pendentes. Preparar homologação não equivale a ativar homologação nem autoriza produção.

A reserva de 30% destina-se a necessidade excepcional identificada, com motivo e consumo registrados e comunicados ao usuário; não é extensão automática da fila normal. Uma orientação expressa posterior do usuário pode autorizar a exceção. Esta regra substitui os tetos anteriores de 5 horas deste projeto e as autorizações genéricas de continuar até esgotar franquia/créditos, salvo nova exceção expressa. Não consumir recursos artificialmente para atingir qualquer limite.

## Prioridade das pendências do Terakron

Planilha oficial de gestão: `outputs/gestao-pendencias/Gestao_Controle_Financeiro.xlsx`. Manter o mesmo nome e caminho nas atualizações; ler a versão vigente e preservar as edições do usuário, fórmulas e histórico, com cópia de segurança antes de gravar. Arquivos anteriores com data permanecem como histórico.

Regra de ouro: toda pendência informada pelo usuário deve ser registrada na planilha de gestão vigente e no roteiro, consolidada com itens existentes e classificada conforme impacto, dependências e prioridades do projeto. Preservar alterações do usuário, fórmulas e histórico da planilha. A atualização documental é imediata. Implementar a pendência imediatamente somente quando o usuário pedir isso explicitamente; caso contrário, mantê-la na fila para a continuidade do desenvolvimento, respeitando a prioridade e orientações vigentes. Por decisão do usuário em 11/11/2026, o antigo TXT foi aposentado; não recriá-lo nem usá-lo para atualizações.

Ao receber uma pendência durante trabalho em andamento, registrá-la e continuar a tarefa ativa sem encerrar o turno apenas pelo registro. Interromper somente quando necessário por prioridade, limite, bloqueio real ou orientação do usuário.

## Regra de ouro — pendências únicas e verificáveis
Por determinação do usuário em 12/11/2026, analisar toda nova pendência antes de registrá-la. Separar pedidos compostos até que cada item tenha um único resultado observável e um critério próprio de aceite. Criação, edição, inativação, reativação e exclusão são entregas distintas quando puderem falhar ou ser validadas separadamente. Manter dependências técnicas explícitas: uma tarefa única não significa ausência de pré-requisitos. Consolidar duplicações por referência a um item canônico; não criar duas implementações para o mesmo resultado. Preservar o texto e o histórico do pedido original como agrupador, sem contá-lo novamente na fila executável. Classificar cada item pela ordem de impacto acima e registrar exceções de prioridade do usuário. Reavaliar a decomposição ao surgir complemento; não marcar um grupo inteiro concluído pelo término de apenas uma parte.

Classificar cada novo item quando for registrado e revisar a fila antes de escolher a próxima etapa. Usar a ordem abaixo, da maior para a menor prioridade:

1. **Erro fatal ou risco crítico.** Aplicativo indisponível, bloqueio geral de acesso, perda ou corrupção de dados, exposição de dados ou falha de isolamento entre usuários. Interromper a operação afetada quando necessário para preservar os dados.
2. **Falha de cálculo ou integridade financeira.** Valores incorretos, duplicação, saldos, faturas, limites, orçamento ou conciliação inconsistentes.
3. **Falha de fluxo.** Um processo existente falha, bloqueia a conclusão ou impede uma ação esperada, como corrigir um lançamento salvo.
4. **Melhoria de fluxo.** Reduzir etapas, retrabalho, ambiguidades e esforço em processos existentes.
5. **Nova funcionalidade.** Acrescentar capacidade ou módulo ao aplicativo.
6. **Layout.** Ajustar posição, dimensões, aparência ou apresentação. Se um problema visual impedir o uso ou a acessibilidade, classificar pelo efeito no fluxo.

Dentro de cada nível, priorizar o impacto sobre dados e usuários, a frequência e as dependências. Pode antecipar uma dependência necessária para concluir item mais prioritário. Agrupar mudanças relacionadas quando isso reduzir retrabalho sem atrasar uma correção importante. Distinguir suspeita de falha confirmada e verificar a evidência antes de marcar a correção como resolvida.

O usuário pode elevar qualquer pendência acima da ordem padrão. Registrar o item, a prioridade solicitada e seu alcance na planilha e no roteiro. A exceção vale para aquele item e preserva as verificações e autorizações de homologação e publicação.

Prioridade zero definida em 08/11/2026: atingir a paridade funcional e visual da versão web com a versão local vigente o mais rápido possível. Usar a versão local como referência, reaproveitar os fluxos e suas regras e manter as proteções do ambiente web. Ordenar as lacunas pela classificação acima. Separar paridade de funcionalidades da migração da base pessoal.

## Ritmo e interface
Entregar uma etapa por vez, mantendo o roteiro em REFERENCIAS_E_ROTEIRO.md atualizado. Priorizar telas limpas: consulta separada do cadastro, ações discretas à direita, formulários em pop-up e agrupamentos expansíveis. Preservar dados e backups antes de migrações.

## Leveza e prioridade dos lançamentos
Regra de ouro reforçada pelo usuário em 04/11/2026: páginas leves em todos os módulos; lançamentos devem ocupar o centro e a maior área útil da página. Cabeçalhos compactos; resumos, saldos, filtros e informações auxiliares ao lado, sem empurrar a lista para baixo. Em telas estreitas, recolher ou reorganizar o painel auxiliar, preservando a prioridade dos lançamentos. Limitar carregamento e consultas ao período/volume exibido e validar o desempenho ao alterar a tela. As demais regras de ouro continuam obrigatórias.

## Identidade e direção de hospedagem
Nome vigente após alteração expressa do usuário em 05/11/2026: Teracron (anteriormente Alhena). Domínio principal definido em 06/11/2026: terakron.com.br. Usuário informa registro de terakron.com.br e terakorn.com; domínio anterior teracron.com.br e terakorn.com devem redirecionar para terakron.com.br. Servidor escolhido: Hostinger KVM2, IP informado 2.25.91.159, com acesso SSH informado pelo usuário. Registro, DNS, contratação e acesso ainda não foram verificados pelo agente. E-mail deve usar terakron.com.br; comparar Google Workspace e alternativas antes da escolha. A prioridade é P32, preparação e operação web inicialmente fictícia. Não confundir informações de acesso com autorização para conectar, alterar DNS, contratar ou publicar: em 06/11 o usuário pediu somente registrar pendências. Preservar caminhos técnicos, dados, backups e compatibilidade ao alterar a marca.

## Retomada independente de 06/11/2026
Retomada posterior em 06/11/2026: usuário autorizou avançar somente nas etapas independentes até 50% usados na janela de 5h; tudo que exija sua interação deve aguardar. DNS foi consultado sem alterações e SSH não interativo recusou autenticação. Não insistir em senha/chave/painéis enquanto estiver ausente. As notas anteriores de somente registro são históricas para esta retomada; não há autorização automática de contratação, publicação ou mutação de dados reais.

## Valores negativos
Regra permanente deste projeto: valores monetários negativos sempre em vermelho, inclusive em avisos centralizados, saldos, extratos, resumos e resultados filtrados. Aplicada por determinação do usuário em 15/10/2026.

## Ícones e limpeza visual
Por orientação do usuário em 17/10/2026, priorizar ações por ícones em vez de botões textuais extensos ou repetidos. Usar símbolos consistentes, dicas ao passar o mouse, nomes acessíveis, foco por teclado e alinhamento das ações à direita. Em confirmações importantes, manter texto curto junto ao ícone quando necessário para evitar ambiguidade. Aplicar o padrão progressivamente ao tocar cada tela.

## Período padrão e dados reais
Por orientação do usuário em 17/10/2026, abrir o extrato e orçamento no mês corrente por padrão; Limpar filtros também retorna ao mês corrente. Permitir escolher outro período explicitamente. O usuário passará a cadastrar dados reais: preservar histórico e backups, nunca inserir operações de exemplo no banco real nem reclassificar registros antigos sem pedido.

## Manutenção documental
Por orientação do usuário em 19/10/2026, atualizar a documentação arquitetural em DOCX/PDF somente quando houver mudança relevante de arquitetura, regras estruturais, decisões tecnológicas ou marcos do projeto. Pequenos ajustes de interface e correções rotineiras ficam no roteiro, sem regenerar os documentos a cada alteração.

## Rotina diária de pendências do usuário
Em cada retomada, consultar a planilha oficial de gestão e `REFERENCIAS_E_ROTEIRO.md` antes de escolher a próxima etapa; consolidar requisitos, preservar histórico e revisar prioridades e dependências. A orientação mais recente prevalece; quando mudar requisito anterior, comunicar Antes → Depois. Marcar como concluído somente após validação suficiente, preservando o histórico. Não implementar todas as novas entradas automaticamente: seguir uma etapa por vez, respeitando limite e autorizações. Atualizar o roteiro quando houver novos requisitos ou conclusão relevante; DOCX/PDF seguem a regra de manutenção documental. O registro histórico do TXT anterior foi preservado em `documentacao/Pendências/Historico_pendencias_ate_20261111.md`, somente para consulta histórica.

## Retorno posterior de 06/11/2026
Usuário voltou e autorizou este ciclo até5% restantes (usedPercent>=95), substituindo somente neste ciclo o teto50% anterior. Está disponível para interação. Informou DNS naHostinger e SSHmanual funcional; conferir acesso efetivo, zonas e mensagens posteriores. Não consumir reset sem pedido. Nenhuma autorização automática de contratação, publicação ou mutação financeira real.

## Estado posterior de infraestrutura e marca — 06/11/2026
Nome vigente:Terakron. Principalterakron.com.br;aliases teracron.com.br e terakron.com,confirmados expressamente pelo usuário. terakorn.com era grafia equivocada e não pertence ao escopo. Todos os seis nomes raiz/www resolveram2.25.91.159 eHTTP503manutenção;A@deprincipal/.com corrigidos noHostinger combackup. VPSKVM2/IPconfirmados no painel. Usuário preparouUFW/kernel/NginxpeloSSH,comprovas no roteiro. Appfinanceiro não publicado. PróximoHTTPS/certificados/redirecionamentos depende de terminalautenticado e usuário;ausente,aguardar interação. Marca/app/ícone egestãoXLSX ainda precisam sincronização posterior. Preservaroriginais/backupse jamaisalterar domínioexternoterakorn.com.

## Pausa expressa — 06/11/2026
Usuário pediu pausa até próxima retomada,semagendamento. Durante orientaçãoSSH,UM COMANDO POR VEZ eaguardarresultado. Adminterakron-admin/chave+sudo eSSHendurecido comprovadosporsaídasdousuário;serviçoterakronsemroot,venveSQLCipherLinuxpreparados. Fixtureem/var/lib/terakron/qa-sqlcipher.r8xcgS preservada;teste.dbe backup.db600. Appnãoimplantado/dadosreaispreservados. Lerroteiroparaestadoenãorepetirinstalaçõesnemusar chavesfictíciasemprodução.


## Regra de ouro — uma versão web
Manter uma única versão do Terakron, com homologação e produção na web. Preparar e validar em homologação privada com dados fictícios. Promover o mesmo pacote aprovado, identificado por versão, manifesto e SHA-256, para produção. Separar serviços, bancos, credenciais e backups dos dois ambientes. Preservar a versão do computador como origem do histórico até conferir a migração. Reaproveitar a interface e as regras financeiras existentes como referência funcional para completar a versão web.


## Regra de ouro — validação e promoção dos próximos ciclos

A partir do ciclo seguinte à 1.0088 r29, publicar sempre o ZIP completo, com manifesto e SHA-256. Promover para produção os mesmos bytes aprovados na homologação web. Preservar o backup e o procedimento de retorno.

Na regressão isolada com bases fictícias, usar dois processos para os testes independentes. Rodar em sequência os testes de desempenho e os que compartilham estado. Registrar os tempos e resultados. Reutilizar a evidência de aprovação em novas tentativas de ativação quando o hash do ZIP for idêntico e a validação aplicável estiver concluída.

Publicação, homologação e retorno de versão não disparam boletins nem e-mails de novidades aos usuários. Os boletins seguem o agendamento próprio e os e-mails transacionais seguem o fluxo da operação.

## Regra de ouro — numeração e dados da versão semanal
Adotar `X.YYYY`. Mudança grande de arquitetura ou de geração incrementa X e reinicia YYYY em 0000 (1.0042 → 2.0000). Melhorias funcionais e correções que mudam comportamento incrementam YYYY em uma unidade (1.0000 → 1.0001). Ajustes estáticos simples, como texto, ícone ou CSS sem efeito funcional, conservam a versão e entram no histórico com data e hash do pacote. A versão histórica local começa em 1.0000. Usar VERSAO como fonte central e vincular versão, hash do pacote e revisão do esquema no manifesto de cada publicação.

A janela semanal é quinta-feira às 14h de Brasília. A revisão assistida verifica homologação, backup recuperável e retorno à versão anterior. A produção web se torna a base oficial após a migração inicial cifrada e conferida da conta privada do titular. As publicações de código posteriores preservam os bancos de produção. Convidados só recebem acesso depois que a versão completa for homologada.


## Regra de ouro — execução contínua em lotes
Por determinação expressa de13/11/2026, implementar melhorias e pendências em lotes e continuar sem encerrar a cada item ou teste. Parar somente ao atingir os limites de uso vigentes, por definição específica do usuário ou por impedimento real que exija participação humana. Acumular alterações relacionadas antes de empacotar/enviar, mantendo validações proporcionais ao risco, documentação e preservação de dados. Não consumir recursos artificialmente apenas para atingir limites.

## Regra de ouro — preservar todas as funcionalidades
Por determinação expressa do usuário em 13/11/2026, nenhuma funcionalidade pode ser removida, desativada, ocultada ou ficar inacessível sem ordem explícita do usuário para isso. Mudanças de layout, refatorações, simplificações e substituições de telas não autorizam eliminar recursos existentes. Se uma funcionalidade mudar de lugar, preservar um acesso claro e equivalente, sem reduzir seu comportamento ou alcance, salvo autorização específica.

Em toda alteração, conferir obrigatoriamente antes e depois a preservação dos recursos existentes: ações e ícones, menus, campos, estados, rotas e fluxos afetados. Comparar com a versão anterior e revisar o diff, incluindo exclusões e substituições de código, para detectar perdas indevidas. Verificar o comportamento e a acessibilidade das ações nos cenários afetados, além da aparência ou presença dos arquivos. Agrupar a conferência no lote quando apropriado, mantendo a rastreabilidade das funcionalidades alteradas e preservadas.

Se a conferência identificar perda não autorizada, corrigir antes de declarar o lote pronto ou promover a versão. Se uma limitação técnica impedir a preservação, registrar o impedimento e solicitar decisão explícita do usuário, sem remover silenciosamente. Registrar no roteiro as verificações e suas limitações; nunca afirmar que todos os recursos foram preservados sem evidência suficiente. Preservar histórico e backups.

## Padrão de importação —15/11/2026
Por orientação expressa do usuário, usar um único conceito de importação para contas e cartões. O nome emConta identifica o cadastro correspondente; cartão não exige outro importador. Usar como padrãoExcel o modeloMDW fornecido(modelo-xls-meudinheiro-3.xlsx), preservando estrutura/cabeçalhos e sem inventar outro modelo ou exigir novas colunas. Adaptar o importador ao padrão; manter prévia,conferência de sinais,destino/fatura e prevenção de duplicatas. Compatibilidade com arquivos anteriores deve ser preservada. Não importar dados reais para testar.

## Regra de ouro — padrão entre páginas e lançamentos
Por determinação expressa do usuário em15/11/2026, manter o mesmo padrão entre páginas,módulos,lançamentos,ícones e layout. O formulário de conta corrente é a referência interna para criação/edição de cartão; acrescentar somente os detalhes próprios de cartão(fatura,parcelamento/recorrência,portador), mantendo apresentação limpa,suave,simples e sem excesso de controles. MDW é referência externa de clareza. Reutilizar componentes/estilos e preservar todas as funções. Campos novos de negócio e mudanças visuais são resultados distintos; registrar/validar separadamente.

Em 26/11/2026, o usuário determinou que cada tipo de operação tenha um único pop-up compartilhado entre páginas e modos. Para conta corrente, Novo lançamento, Editar lançamento e Revisar importação abrem o mesmo componente. O mesmo vale para os três fluxos de cartão de crédito. Manter a estrutura, os campos e as ações no mesmo padrão e mudar o título conforme o contexto. Preservar valores, regras, navegação e ações específicas que já existem. Na importação, o lápis chama o pop-up compartilhado e o painel lateral mostra os dados da conta, do cartão ou da fatura. Exibir uma prévia funcional local e aguardar aprovação expressa antes de aplicar qualquer alteração visual.

## Regra de ouro — preservar o rascunho em criação e edição
Em 26/11/2026, o usuário determinou que mudar um campo ou receber uma sugestão automática preserve os dados já informados pelo usuário. Se a mudança tornar os dados incompatíveis, informar exatamente o conflito em uma janela com botão X, manter o formulário e os dados digitados abertos e devolver o foco ao campo que precisa de correção. Preservar as validações antes de gravar e obter aprovação da prévia local para o aviso visual.

## Comandos para o operador —16/11/2026
Sempre apresentar comandos em bloco de código separado para copiar. Durante orientaçãoSSH/sudo, passar um comando por etapa e aguardar resultado; não colocar o comando somente em uma pergunta de formulário.

### Regra de ouro — lotes em TXT chamados pelo PowerShell — 30/11/2026

Por determinação expressa do usuário, entregar os comandos de lote em arquivo TXT local e fornecer também, em bloco de código, o comando PowerShell que lê esse arquivo com Get-Content -LiteralPath -Raw -Encoding UTF8 e executa seu conteúdo usando ScriptBlock. Não exigir copiar manualmente todo o TXT nem fornecer execução direta de PS1 bloqueada pela política do Windows. Não alterar permanentemente a política de execução. Conferir caminho, sintaxe e conteúdo do lote antes de entregar o comando. O lote deve interromper ao falhar, conferir os hashes aplicáveis e condicionar a ativação à aprovação das validações. A entrega em lote não amplia o ambiente nem as ações autorizadas; produção depende de autorização própria. Esta orientação substitui a exigência de um comando por etapa quando o usuário solicitar execução em lote.

## Marca e comunicações — 17/11/2026
Usar a denominação TeraKron, o logotipo oficial fornecido (referência v6) e o slogan vigente “Organize. Proteja. Cresça.” no site, documentos e comunicações, inclusive e-mails. Preservar os arquivos e o desenho da marca. Mensagens HTML devem ter alternativa textual legível, sem depender de imagens externas, pixels de rastreamento ou fontes remotas. Não declarar registro de marca sem comprovação.

## Transição de acesso — 17/11/2026
Contas antigas continuam entrando por apelido e usando todas as funcionalidades, mesmo sem e-mail cadastrado/confirmado. Mostrar aviso para completar o e-mail, sem bloquear uso. Novos cadastros devem confirmar e-mail antes da conclusão; convite fica no cadastro, sem etapa Tenho um convite separada. Recuperação automática por senha temporária enviada ao endereço confirmado, seguida de nova senha e confirmação, com retorno ao login. Ajuda assistida acessível em Preciso de ajuda, sem expressão Código do operador na interface. Novas emissões de convite, confirmação e recuperação valem48h nesta fase; não reviver códigos consumidos/expirados nem estender sessão/grant restrito. Textos institucionais usam TeraKron como responsável por instrução do usuário; identificação jurídica permanece pendente e não deve ser inventada.

## Consolidação de pendências iguais — 17/11/2026
Por orientação expressa do usuário, pendências iguais podem e devem ser condensadas em um único item canônico. Incorporar complementos, evidências e histórico dos pedidos no mesmo resultado, preservando referências e a prioridade aplicável. Não contar duplicatas como entregas distintas nem criar implementações paralelas. Esta consolidação complementa a regra de pendências únicas: separar resultados que possam falhar ou ser validados independentemente, mas unificar pedidos que tenham o mesmo resultado e critério de aceite.

## Regra de ouro — sobriedade visual (03/12/2026)
O usuário quer um layout clean, até espartano. Usar hierarquia discreta, espaçamento harmonioso e poucos elementos competindo pela atenção. Manter visíveis o resultado, as decisões e as divergências. Deixar a composição e a origem acessíveis no próprio contexto, com legibilidade em desktop e celular.

O Extrato mantém a grade de lançamentos em formato de planilha. Nas demais páginas, formulários, consultas e prévias, apresentar os dados em campos agrupados por assunto. Colocar o rótulo pequeno e legível acima do valor, com uma única linha fina abaixo e espaço entre os campos. Indicar o foco por teclado de forma perceptível. Exibir valores originais e ajustes junto ao campo correspondente, manter as informações e ações acessíveis e reorganizar os grupos no celular. Usar a conferência de notas como primeira referência visual, com prévia aprovada antes da aplicação em cada fluxo.

## Reforço do visual leve — 17/11/2026
O visual do site deve ser leve, clean, suave e consistente entre páginas, incluindo entrada/cadastro/recuperação. Títulos discretos, ícones sutis e linhas finas em cinza claro; manter contraste, legibilidade, foco e teclado acessíveis. Pedido da captura aa44d605-b942-452d-b16e-a4b322b33cfd registrado com prioridade alta para título de entrada, olho de senha e bordas. Usuário determinou expressamente apenas registro neste recebimento, sem alterar o aplicativo.


## Regra de ouro — datas em português do Brasil — 19/11/2026
Por determinação expressa do usuário, toda data exibida ou digitada na interface deve seguir o padrão brasileiro: datas completas em DD/MM/AAAA e competências/mês da fatura em MM/AAAA. Aceitar digitação sem separadores com inserção automática. Mensagens, listas, formulários, prévias e documentos destinados ao usuário devem ser consistentes. Preservar os formatos canônicos internos e contratos de API quando necessários à integridade; isso não autoriza exibir ISO ao usuário. Manter calendário, teclado, validação de datas e regras de fatura. Aplicar o padrão aos componentes compartilhados e verificar os fluxos afetados, sem remover recursos.

## Regra de ouro — tutorial e Ajuda a cada ciclo

Ao final de cada ciclo, depois de validar as mudanças, criar um tutorial rápido em português do Brasil para a versão. Explicar o que mudou e como usar, com passos curtos e imagens ilustrativas com dados fictícios quando ajudarem. Incluir o tutorial na seção Ajuda da versão em homologação e conferir se está acessível pelo menu. Ao promover a versão aprovada, publicar o mesmo tutorial na Ajuda de produção. A Ajuda de cada ambiente deve disponibilizar somente o PDF da versão ativa. A cada publicação, retirar os links e arquivos de tutoriais antigos da versão servida. Preservar os pacotes históricos e backups para retorno de versão.

Exemplo de tema para a Ajuda: Como fazer um lançamento de débito ou crédito. Mostrar onde criar o lançamento, como escolher Despesa para uma saída ou Receita para uma entrada, preencher data, valor e conta, e conferir o lançamento após salvar. Explicar separadamente a compra no cartão de crédito e sua fatura para evitar confusão com uma entrada de dinheiro.

Exemplo de tema para a Ajuda: Como criar uma conta bancária. Mostrar onde abrir o cadastro de contas, como preencher o nome, a data e o saldo inicial, e como conferir a conta após salvar. Explicar que o saldo inicial representa quanto havia na conta na data informada.

Exemplo de tema para a Ajuda: Como lançar uma despesa no cartão de crédito. Mostrar onde abrir Cartões, selecionar o cartão e cadastrar uma compra com data, valor e número de parcelas. Orientar a conferir a fatura de cada parcela e explicar que o pagamento da fatura não deve ser lançado como uma segunda despesa.

Exemplo de tema para a Ajuda: Como montar o orçamento mensal. Mostrar como escolher o mês, definir valores por categoria e acompanhar o previsto e o realizado. Organizar a Ajuda por módulo e ampliar a coleção a cada ciclo com guias das tarefas que o usuário realiza, atualizando os guias existentes quando o fluxo mudar.

## Regra de ouro — atualização da Ajuda por operação — 22/11/2026
Cada tópico da Ajuda tem um link para o tutorial web correspondente, aberto em nova aba. Explicar a finalidade e o passo a passo com ilustrações e exemplos fictícios. Ao alterar uma operação ou função, atualizar o tópico no mesmo lote e conferir que o link abre a seção correta da versão. Revisar lacunas da Ajuda ao incluir uma função. O guia PDF da versão continua disponível como documento complementar da versão ativa.

## Regra de ouro — calendário e apresentação da competência — 22/11/2026
Campos de data usam o calendário dentro da própria borda. Quando o campo representa apenas mês e ano, exibir o mês por extenso e o ano (Novembro 2026). Se o espaço for insuficiente, abreviar (Nov/26). A orientação substitui somente a apresentação anterior de MM/AAAA nos campos de competência. Na edição, manter máscara numérica MM/AAAA, calendário e formato interno AAAA-MM. Datas completas continuam em DD/MM/AAAA.
## Modelo recomendado por tarefa

Indicar brevemente o modelo recomendado ao iniciar uma tarefa ou mudar de frente de trabalho. Usar Astra como recomendação para mudanças complexas de arquitetura, segurança, dados ou restauração; Sol para implementação e regressões rotineiras; Terra para inspeção visual. A escolha e qualquer troca de modelo ficam com o usuário.

## Regra de ouro — alinhamento visual
Alinhar ícones, caixas e textos em todas as páginas e pop-ups. Centralizar ações adjacentes, como o botão +, na altura do campo correspondente. Rótulos, links auxiliares e mensagens de validação devem preservar esse alinhamento, inclusive no celular.

## Prévia de layout
Para cada mudança de layout, apresentar uma prévia funcional em arquivo HTML local com dados fictícios. Aguardar aprovação antes de alterar a interface do aplicativo.

Qualquer alteração visual exige uma prévia funcional em arquivo HTML local com dados fictícios, inclusive quando houver comando expresso. Mostrar a prévia e obter aprovação expressa do visual antes de aplicar na interface. Não trocar os símbolos ou mudar as dimensões de ícones aprovados sem comando expresso ou aprovação expressa. Registrar os tamanhos de seta e de mais aprovados e preservá-los em todos os temas.

Manter `documentacao/icones_dinheiro_patrimonio.xlsx` como catálogo de ícones financeiros. Registrar o uso, o símbolo escolhido, a situação da aprovação e a prévia, quando aplicável. Atualizar a situação quando a escolha for aplicada ou substituída.

## Extensões de importação de lançamentos

Limitar a três famílias: CSV (`.csv`), Excel (`.xls` para Excel 97–2003 e `.xlsx`) e OFX (`.ofx`). A extensão seleciona o leitor, e a estrutura do arquivo e os cabeçalhos determinam a compatibilidade. Validar em prévia antes da gravação.

Exceção autorizada em 24/11/2026 para a Caixa Econômica Federal (CEF): aceitar também PDF de extrato ou fatura com emissor e tabela reconhecidos. Os demais bancos mantêm CSV, XLS, XLSX e OFX.

## Open Finance Brasil

A integração bancária do TeraKron será sempre somente leitura. Solicitar apenas os dados autorizados necessários a extratos e faturas. Excluir do escopo iniciação de pagamentos, Pix, transferências e qualquer escrita em contas bancárias. A confirmação interna de uma importação grava somente no TeraKron.

## Novidades da publicação

Por orientação de 07/12/2026, os boletins de novidades saem às quartas e aos domingos às 18h em America/Sao_Paulo. Usar as cinco principais mudanças publicadas desde o último boletim do destinatário, ou as disponíveis se houver menos de cinco. O assunto e o conteúdo apresentados ao destinatário omitem a versão. Preservar a verificação HTTPS da produção, o descadastro e o controle interno de entrega, incluindo resultados incertos. A publicação, a homologação e o retorno de versão não disparam boletins. Os e-mails transacionais, inclusive os códigos de confirmação de cadastro, seguem o fluxo da operação.

A partir da 1.0088, novos cadastros são públicos e exigem a confirmação do e-mail antes da criação da conta. Preservar as contas existentes e o uso dos convites anteriormente emitidos para seus apelidos reservados.

## Regra de ouro — inteligência e automação progressiva — 30/11/2026

Por determinação expressa do usuário, trazer inteligência ao TeraKron e transformar ações repetitivas em automação. Em cada evolução, avaliar como reconhecer o contexto, reaproveitar dados e decisões já confirmadas e reduzir etapas manuais. O aprendizado contínuo deve aproveitar correções e escolhas confirmadas pelo usuário, preservar suas edições e manter as preferências e regras no respectivo usuário/espaço de trabalho.

Na importação, evoluir para o reconhecimento automático do documento e da estrutura pelos cabeçalhos, conteúdo das colunas e blocos do arquivo. Reconhecer extrato de conta e fatura de cartão, titular/portadores, período, datas, valores e sinais, descrição/favorecido, forma de pagamento, parcelas, identificadores, saldos e totais. Reconstruir descrições em várias linhas e distinguir movimentações de cabeçalhos, resumos, rodapés, saldos e agendamentos. Traduzir as informações para o modelo interno e conferir a consistência financeira antes da confirmação.

A identificação automática passa a ser o fluxo principal pretendido. Substituir progressivamente a seleção inicial extensa de bancos por envio do arquivo e apresentação do resultado reconhecido. Em ambiguidades, oferecer confirmação ou mapeamento pontual e reutilizar os perfis confirmados nas próximas importações. Preservar acesso manual equivalente aos perfis, leitores e recursos já existentes. Apresentar prévia funcional e obter aprovação antes de aplicar a mudança visual. Registrar reconhecimento, origem e ajustes para que o usuário possa conferir a importação e corrigir o aprendizado.

Complemento de 30/11/2026: na tela inicial de importação, a escolha do tipo contém somente Conta corrente e Cartão de crédito. Retirar a grade de bancos, emissores e modelos dessa escolha. O reconhecimento do formato acontece pelo arquivo. Conta/cartão de destino e demais campos necessários continuam no fluxo. Quando houver ambiguidade, solicitar uma decisão pontual de mapeamento ou interpretação no contexto da prévia. Este complemento substitui a proposta anterior de manter seleção manual de banco na tela inicial.

Complemento de 30/11/2026 — Colunas desconhecidas e aprendizado: quando o importador não identificar o significado de uma coluna, perguntar ao usuário qual informação ela representa e oferecer Ignorar. Guardar o mapeamento e a decisão de ignorar no perfil do respectivo usuário/espaço e formato. Uma coluna ignorada por uma pessoa continua disponível para as demais. O aprendizado geral agrega interpretações de estrutura e significado para sugerir em novos arquivos, com rastreabilidade e validação, sem incluir dados pessoais/financeiros das linhas. Preferências individuais têm prioridade sobre sugestões gerais, podem ser revistas e não alteram lançamentos anteriores. Ignorar não vira regra geral de descarte. A evolução deve permitir demonstrar separadamente o reconhecimento, o aprendizado geral e a personalização individual.

## Regra de ouro — pop-ups compactos — 01/12/2026
Por determinação expressa do usuário, os pop-ups devem ser compactos e aproveitar melhor o espaço disponível. Agrupar campos relacionados lado a lado quando a largura permitir, reduzir espaçamentos excessivos e evitar blocos altos desnecessários. Manter legibilidade, áreas de interação, alinhamento, teclado e acesso a todas as funções; adaptar ao celular sem compressão ou corte. Opções auxiliares podem ficar em agrupamentos expansíveis com rótulo claro. Novas apresentações continuam exigindo prévia funcional e aprovação antes de aplicar.

## Revisão ao liberar testes
Ao liberar um teste no TeraKron, informar o ambiente, o endereço e a revisão esperada no cabeçalho (por exemplo, IA-20261202-r03). Conferir a revisão exibida com a resposta do processo antes de orientar o usuário a testar.

## Revisões locais da versão 1.0084 — 03/12/2026
Manter 1.0084 como versão numérica enquanto a homologação local evolui de r1 até r20. Depois da r20, a próxima entrega muda a versão numérica e reinicia em r1. Exibir a revisão junto da versão somente no cabeçalho da homologação local 50941, usando o manifesto do pacote ativo. Nas versões web, exibir a versão numérica.

## Validação visual na homologação local — 06/12/2026

Por orientação do usuário, aplicar e testar mudanças visuais diretamente na homologação local. Usar a versão ativa desse ambiente para o usuário ver o resultado e orientar os refinamentos. Esta orientação substitui, para a homologação local, as exigências anteriores de aprovação prévia de layout ou de HTML demonstrativo. A ativação em outros ambientes continua sujeita às autorizações correspondentes.

## Regra de ouro — limite das revisões locais — 12/12/2026

Por determinação expressa do titular, ao chegar à revisão r99, a entrega seguinte incrementa a versão numérica e reinicia em r1 (por exemplo, 1.0088 r99 → 1.0089 r1). Esta regra substitui os tetos históricos de revisão local. Exceção expressa para a entrega já executada de hoje: preservar 1.0088 r100, sem renomear ou alterar o pacote instalado. A próxima entrega após essa exceção será 1.0089 r1. Registrar versão, revisão e SHA-256 nos controles e manter as autorizações de cada ambiente; a mudança de numeração não autoriza publicação web ou produção.
