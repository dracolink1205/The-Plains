
window.ThePlainsFunctions.register('biome.montagne.decorations', function(world, x, surfaceY, z) {
    if (surfaceY >= 48) {
        world.setBlock(x, surfaceY, z, 12);
        if (surfaceY >= 52 && world.getBlock(x, surfaceY + 1, z) === 0) world.setBlock(x, surfaceY + 1, z, 12);
    }
});
