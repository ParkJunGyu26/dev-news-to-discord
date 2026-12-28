// Google Apps Script. GitHub's own schedule can be hours late, so this presses its start button. See README.md.
function startNotifier() {
  const token = PropertiesService.getScriptProperties().getProperty('GITHUB_START_TOKEN');
  for (const workflow of ['github.yml', 'codeberg.yml']) {
    UrlFetchApp.fetch(`https://api.github.com/repos/ParkJunGyu26/dev-news-to-discord/actions/workflows/${workflow}/dispatches`, {
      method: 'post',
      contentType: 'application/json',
      headers: {Authorization: `Bearer ${token}`},
      payload: JSON.stringify({ref: 'main', inputs: {quiet: 'true'}}),
    });
  }
}
