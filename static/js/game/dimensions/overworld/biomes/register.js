
/* The Plains biome registry: altitude, vegetation, temperature and humidity. */
class OverworldBiomeRegistry {
    constructor() {
        this.biomes = new Map();
        this.defaultBiome = null;
    }
    register(data) {
        if (!data || typeof data.id !== 'string' || !data.id || typeof data.name !== 'string' || !data.name || typeof data.dimension !== 'string' || !data.dimension) {
            console.error('Biome YAML invalide : id, name et dimension sont requis.', data);
            return null;
        }
        for (const key of ['surfaceBlock','subSurfaceBlock','stoneBlock','baseHeight','elevationScale','detailScale']) {
            if (!Number.isFinite(Number(data[key]))) {
                console.error(`Biome ${data.id}: ${key} doit être numérique.`);
                return null;
            }
        }
        const biome = {
            ...data,
            surfaceBlock:Number(data.surfaceBlock),
            subSurfaceBlock:Number(data.subSurfaceBlock),
            stoneBlock:Number(data.stoneBlock),
            baseHeight:Number(data.baseHeight),
            elevationScale:Number(data.elevationScale),
            detailScale:Number(data.detailScale),
            generateDecorations:typeof data.generateDecorations === 'function' ? data.generateDecorations : (() => {})
        };
        this.biomes.set(biome.id, biome);
        if (!this.defaultBiome || biome.id === 'plaine') this.defaultBiome = biome;
        return biome;
    }
    get(id) { return this.biomes.get(id) || null; }
    getAll() { return [...this.biomes.values()]; }

    getClimateAt(x, z, perlin) {
        const temperature = perlin.noise(x * 0.00038 + 1000, z * 0.00038 + 1000);
        const humidity = perlin.noise(x * 0.00038 - 1000, z * 0.00038 - 1000);
        const vegetation = perlin.noise(x * 0.0011 + 350, z * 0.0011 - 350);
        const continental = perlin.noise(x * 0.00026 + 2500, z * 0.00026 - 2500);
        const altitude = 18 + perlin.noise(x * 0.012 + 120, z * 0.012 - 120) * 24
            + perlin.noise(x * 0.03, z * 0.03) * 8;
        return { altitude, vegetation, temperature, humidity, continental };
    }

    _axisPenalty(value, range) {
        if (!range || !Number.isFinite(Number(range.min)) || !Number.isFinite(Number(range.max))) return 0;
        const min = Number(range.min), max = Number(range.max);
        const center = (min + max) * 0.5;
        const half = Math.max(0.08, (max - min) * 0.5);
        const outside = value < min ? (min - value) / half : value > max ? (value - max) / half : 0;
        const inside = Math.abs(value - center) / half * 0.18;
        return outside * 2.4 + inside;
    }

    getBiomeAt(x, z, perlin) {
        if (!perlin || typeof perlin.noise !== 'function') return this.defaultBiome || this._fallback();
        const climate = this.getClimateAt(x, z, perlin);
        const candidates = [...this.biomes.values()].map(biome => {
            const c = biome.criteria || {};
            const score =
                this._axisPenalty(climate.altitude, c.altitude) * 1.15 +
                this._axisPenalty(climate.vegetation, c.vegetation) * 0.8 +
                this._axisPenalty(climate.temperature, c.temperature) * 1.0 +
                this._axisPenalty(climate.humidity, c.humidity) * 1.0;
            return { biome, score };
        }).sort((a,b) => a.score - b.score);
        if (!candidates.length) return this._fallback();

        const best = candidates[0];
        const second = candidates[1];
        // Smooth continuous terrain parameters across nearby climate regions.
        if (second && second.score - best.score < 0.42) {
            const blend = Math.max(0, Math.min(0.42, (0.42 - (second.score - best.score)) / 0.42)) * 0.32;
            return {
                ...best.biome,
                baseHeight:best.biome.baseHeight * (1-blend) + second.biome.baseHeight * blend,
                elevationScale:best.biome.elevationScale * (1-blend) + second.biome.elevationScale * blend,
                detailScale:best.biome.detailScale * (1-blend) + second.biome.detailScale * blend,
                transitionBiome:second.biome.id,
                transitionWeight:blend
            };
        }
        return best.biome;
    }

    _fallback() {
        return this.defaultBiome || {
            id:'default', name:'Biome par défaut', surfaceBlock:3, subSurfaceBlock:2,
            stoneBlock:1, baseHeight:18, elevationScale:10, detailScale:2,
            generateDecorations:() => {}
        };
    }
}
window.overworldBiomeRegistry = new OverworldBiomeRegistry();
