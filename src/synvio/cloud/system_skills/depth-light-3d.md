---
name: depth-light-3d
title: Depth, light and glow
category: motion
description: Make 3D and 2D scenes look rich: lighting rigs, reflections, bloom, fog, layered depth. Use for any hero shot or product scene.
version: 1
---
# Depth, light and glow

## three.js lighting rig
```js
renderer.toneMapping = THREE.ACESFilmicToneMapping
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new THREE.RoomEnvironment(), 0.04).texture
const key = new THREE.DirectionalLight(0xffffff, 1.6); key.position.set(-4, 4, 5)
const rim = new THREE.DirectionalLight(0xffc6a0, 2.2); rim.position.set(3, 2, -5)
```
- Materials: MeshPhysicalMaterial with clearcoat 0.6–1 for glossy, roughness 0.25–0.45.
- Bloom: EffectComposer + RenderPass + UnrealBloomPass(strength 0.4–0.9, radius 0.4, threshold 0.8) + OutputPass, then composer.render() in render.
- Fog (scene.fog) or a dark radial background adds depth.

## 2D depth
- Three layers minimum: background gradient, midground shapes, foreground highlights or particles.
- Glow: ctx.shadowBlur 20–60 with a light shadowColor, or draw with globalCompositeOperation = 'lighter'.
- Vignette: radial gradient from transparent to rgba(0,0,0,.5) at the edges.

## Avoid
Flat single-colour backgrounds with one object in the middle; pure black shadows; over-saturated bloom.
