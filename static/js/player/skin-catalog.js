/* Catalogue commun des skins natifs et des skins fournis par les Asset Packs. */
(function () {
  'use strict';
  let catalogPromise;
  let catalog = [];
  async function load(force = false) {
    if (!catalogPromise || force) {
      catalogPromise = fetch('/api/skins', { cache: 'no-store' })
        .then(response => { if (!response.ok) throw new Error('Catalogue de skins indisponible'); return response.json(); })
        .then(data => { catalog = Array.isArray(data.skins) ? data.skins : []; return catalog; })
        .catch(error => { console.warn('[The Plains] Impossible de charger les skins:', error); catalog = [{ id: 'base:Paul.png', name: 'Paul', url: '/static/assets/textures/player/skins/Paul.png' }]; return catalog; });
    }
    return catalogPromise;
  }
  async function get(id) {
    const entries = await load();
    return entries.find(item => item.id === id) || entries.find(item => item.id === 'base:Paul.png') || null;
  }
  window.LaPlaineSkinCatalog = Object.freeze({ load, get, getUrl: async id => (await get(id))?.url || '/static/assets/textures/player/skins/Paul.png' });
  load();
})();
