
(function (global) {
    'use strict';
    const cache = new Map();
    const loadedScripts = new Set();

    async function getCategory(category) {
        if (!/^(blocks|biomes|dimensions|recipes)$/.test(category)) throw new Error('Catégorie de contenu invalide.');
        if (!cache.has(category)) {
            const response = await fetch(`/api/content/${category}`, { cache: 'no-store' });
            if (!response.ok) throw new Error(`Impossible de charger le contenu YAML : ${category}`);
            const payload = await response.json();
            cache.set(category, Array.isArray(payload.files) ? payload.files : []);
        }
        return cache.get(category);
    }

    async function loadFunction(file) {
        if (typeof file !== 'string' || !/^[a-zA-Z0-9_./-]+\.js$/.test(file) ||
            file.split('/').some(part => !part || part === '.' || part === '..')) {
            throw new Error(`Chemin de fonction invalide : ${file}`);
        }
        if (loadedScripts.has(file)) return;
        await new Promise((resolve, reject) => {
            const script = document.createElement('script');
            script.src = `/static/js/game/functions/${file.split('/').map(encodeURIComponent).join('/')}`;
            script.onload = resolve;
            script.onerror = () => reject(new Error(`Fonction JS introuvable : ${file}`));
            document.head.appendChild(script);
        });
        loadedScripts.add(file);
    }

    async function resolveFunctions(definition) {
        const functions = definition.functions || {};
        for (const [method, reference] of Object.entries(functions)) {
            if (!reference || typeof reference !== 'object' || typeof reference.id !== 'string') continue;
            if (reference.file) await loadFunction(reference.file);
            const callback = global.ThePlainsFunctions?.get(reference.id);
            if (typeof callback !== 'function') throw new Error(`Fonction YAML non enregistrée : ${reference.id}`);
            definition[method] = callback;
        }
        delete definition.functions;
        return definition;
    }

    async function loadBlocks() {
        const files = await getCategory('blocks');
        for (const entry of files) {
            if (!entry.data || !global.blockRegistry) continue;
            global.blockRegistry.register(entry.data);
        }
        return files.length;
    }

    async function loadBiomes() {
        const files = await getCategory('biomes');
        for (const entry of files) {
            if (!entry.data || !global.overworldBiomeRegistry) continue;
            const definition = await resolveFunctions({ ...entry.data });
            global.overworldBiomeRegistry.register(definition);
        }
        return files.length;
    }

    async function loadDimensions() {
        const files = await getCategory('dimensions');
        for (const entry of files) {
            const data = entry.data;
            if (!data || !global.dimensionRegistry) continue;
            let canAccess = null;
            if (data.access?.file) {
                await loadFunction(data.access.file);
                canAccess = global.ThePlainsFunctions?.get(data.access.id) || null;
            }
            const biomeRegistry = global[data.biomeRegistry] || global.overworldBiomeRegistry;
            if (!biomeRegistry) throw new Error(`Registre de biomes absent pour la dimension ${data.id}`);
            global.dimensionRegistry.register({
                id: data.id,
                name: data.name,
                biomeRegistry,
                canAccess
            });
        }
        return files.length;
    }

    async function loadRecipes() {
        return getCategory('recipes');
    }

    global.ThePlainsContent = Object.freeze({
        loadBlocks, loadBiomes, loadDimensions, loadRecipes,
        getCategory
    });
})(window);
