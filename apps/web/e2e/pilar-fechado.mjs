// Preparo do QA visual: mostra a última rodada com o pilar de Security todo em ok,
// para medir o fecho da tela. Só altera a resposta dentro do navegador de teste.
export async function antes(page) {
  await page.route('**/api/v1/diagnostics', async (route) => {
    const resposta = await route.fetch();
    const corpo = await resposta.json();
    for (const { last_run: rodada } of corpo.sites) {
      if (!rodada) continue;
      const itens = rodada.itens.filter((item) => item.pilar === 'security');
      for (const item of itens) {
        Object.assign(item, { estado: 'ok', como_resolver: '', evidencia: 'Exemplo para medir a tela com o pilar fechado.' });
      }
      Object.assign(rodada.resumo.security, {
        ok: itens.length, atencao: 0, problema: 0, nao_verificado: 0, manual: 0,
        total: itens.length, verificaveis: itens.length, completo: true,
      });
    }
    await route.fulfill({ response: resposta, json: corpo });
  });
}
