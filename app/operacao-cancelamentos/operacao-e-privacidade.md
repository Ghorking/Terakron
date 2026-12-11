# Operação da beta e privacidade

## Inventário de dados e finalidades
| Grupo | Uso no aplicativo | Local de tratamento |
|---|---|---|
| Apelido, endereço de e-mail, confirmação e vínculo com o espaço | Entrar, validar o endereço e restringir acesso ao titular | Identidade SQLCipher no VPS |
| Hash e salt da senha, sessões, fatores, tentativas e dispositivos confiáveis | Autenticar e revogar acesso | Identidade no VPS e cookies de sessão ou confiança no navegador |
| Convite, confirmação, recuperação e aceite versionado | Habilitar cadastro, recuperar acesso e identificar o aviso aceito | Identidade no VPS. O transporte SMTP recebe destinatário e conteúdo da mensagem |
| Contas, cartões, portadores, categorias, contatos, valores, datas, descrições e comprovantes quando existentes | Organizar as operações do titular e calcular extratos e faturas | Espaço financeiro do titular e arquivos enviados |
| Preferência de novidades e histórico de envio | Respeitar descadastro e evitar duplicações | VPS e transporte SMTP |
| Cliques e falhas do cadastro de cartões | Diagnosticar o fluxo por usuário | Registro de diagnóstico do aplicativo |
| Marcadores pseudônimos de encerramento e assinatura | Impedir o retorno de uma conta excluída após restauração | Registro no VPS e cópia operacional separada. A réplica OneDrive aguarda ativação |
| Cópias históricas cifradas | Recuperar a operação mediante restauração filtrada | Backup do VPS e inventário do operador |

## Cookies e armazenamento local
A sessão é enviada em cookie Secure, HttpOnly e SameSite=Strict. A opção de confiar no dispositivo durante a autenticação por segundo fator emite um cookie distinto. O navegador guarda preferências de apresentação, data do último lançamento por espaço, progresso da dica e referência de prévia de importação pendente. Remover o armazenamento local pode apagar essas preferências e interromper a retomada da prévia. O verificador do servidor continua responsável por autorizar operações. As páginas informativas desta revisão usam HTML, CSS e imagem do próprio domínio. O link de suporte abre o cliente de e-mail. A revisão de código não atesta a configuração de extensões do navegador ou dos serviços do provedor.

## Atendimento a incidente
1. O operador registra horário, ambiente, versão, sintoma e alcance conhecido. Usa identificadores de diagnóstico e restringe acesso às evidências.
2. Se houver acesso indevido ou risco para saldos, contenha a rota afetada, preserve evidências e revogue sessões ou credenciais comprometidas conforme o incidente. Registre cada medida e seu horário.
3. Identifique quais espaços e quais classes do inventário foram afetados. Distinga exposição confirmada de hipótese. Encaminhe a avaliação de comunicações obrigatórias ao responsável pelo tratamento.
4. Prepare a correção em ambiente isolado. Se houver restauração, reaplique o registro externo atualizado de encerramentos e confira o financeiro de um titular preservado antes de reabrir.
5. Registre a autorização de retorno, o resultado dos testes, destinatários das comunicações necessárias e a ação preventiva. O operador acompanha os diagnósticos após a reabertura.

## Escolha para celular
Para extratos, cartões e orçamento, manter a aplicação web responsiva como primeira entrega. Ela usa o mesmo login, as mesmas regras de cálculo e a mesma versão servida pelo VPS. Uma aplicação nativa exigiria distribuição por plataforma e sincronização dos dados. Uma PWA instalável pode oferecer um atalho à tela inicial, preservando acesso online ao mesmo servidor. Durante a beta, manter operações financeiras online para evitar divergência entre dispositivos. Avaliar instalação separadamente de um eventual modo offline.

## Sincronização entre dispositivos
O celular e o computador abrem o mesmo espaço autenticado no VPS. Uma alteração confirmada pelo servidor passa a aparecer no outro dispositivo ao consultar novamente. Em falha de rede após salvar, consultar o extrato antes de repetir a operação. O atalho instalável inicia em / e precisa de rede. Não replica o banco financeiro no aparelho. Preferências locais e o progresso do minicurso pertencem a cada navegador.
