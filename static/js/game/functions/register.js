
/* The Plains function registry: small JS extensions referenced by YAML content. */
(function (global) {
    'use strict';
    const functions = new Map();
    const api = Object.freeze({
        register(id, callback) {
            if (typeof id !== 'string' || !/^[a-z0-9_.-]+$/i.test(id) || typeof callback !== 'function') {
                throw new TypeError('Déclaration de fonction The Plains invalide.');
            }
            if (functions.has(id)) throw new Error(`Fonction déjà enregistrée : ${id}`);
            functions.set(id, callback);
            return callback;
        },
        get(id) { return functions.get(id) || null; },
        has(id) { return functions.has(id); },
        getAll() { return [...functions.keys()]; }
    });
    global.ThePlainsFunctions = api;
})(window);
