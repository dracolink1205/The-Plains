
window.ThePlainsFunctions.register('biome.plaine_enneigee.decorations', function(world, x, surfaceY, z, perlin) {
    const treeNoise = perlin.noise(x * 0.08, z * 0.08);
    if (treeNoise > 0.65 && (x + z * 17) % 13 === 0 && world.getBlock(x, surfaceY + 1, z) === 0) {
        window.Generation?.generateTree?.(world, x, surfaceY + 1, z);
        return;
    }
    const snowNoise = perlin.noise(x * 0.3, z * 0.3);
    if (world.getBlock(x, surfaceY + 1, z) === 0 && snowNoise > -0.1) {
        // La version 0.1 référence l'ID 14, absent de son registre de blocs.
        // On utilise le bloc de neige existant (ID 12) pour éviter un bloc fantôme.
        world.setBlock(x, surfaceY + 1, z, 12);
    }
});
