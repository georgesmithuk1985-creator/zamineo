#version 440
// The empty studio on the Home page: a paper sweep under one soft key light. lit rises while a file is held over it.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float radius;
    float lit;
    float cx;
    vec2 size;
    vec4 ray;
    vec4 wall;
    vec4 ground;
    float bright;
};
float hash(vec2 p) { vec3 q = fract(vec3(p.xyx) * 0.1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
float sd(vec2 p, vec2 b, float r) { vec2 q = abs(p) - b + r; return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r; }
void main() {
    vec2 uv = qt_TexCoord0;
    float asp = size.x / size.y;
    float x = (uv.x - cx) * asp;
    float y = uv.y;
    float power = 0.92 + 0.50 * lit;
    // paper sweep: the wall rolls into the floor without an edge
    float bend = smoothstep(0.52, 0.86, y);
    vec3 paper = mix(wall.rgb * 1.08, ground.rgb * 1.35, bend * (1.0 - bright));
    // key light: a large softbox above, its glow on the wall and its pool on the floor
    float glow = exp(-(x * x * 0.62 + pow(max(y - 0.10, 0.0) / 0.62, 2.0)));
    float hot = exp(-(x * x * 2.6 + pow(y / 0.34, 2.0)));
    float pool = exp(-(x * x * 0.55 + pow(abs(y - 0.93) / 0.24, 2.0)));
    float calm = min(1.0, 0.30 + asp * 0.21);                    // a tall stage gets less light, or it turns grey
    vec2 v = vec2(x * 0.62, (y - 0.40) * 1.15);
    float shade = 0.35 + 0.65 * exp(-dot(v, v) * 1.5);
    power *= calm;
    vec3 lamp = vec3(0.112) + wall.rgb * 0.82;                                 // the light carries the colour of the wall
    vec3 c = paper + lamp * glow * power * (1.0 - 0.45 * bend);
    c += lamp * 0.72 * hot * power;
    c += lamp * 0.90 * pool * power * bend;
    c *= shade * 0.5 + 0.5;
    c = mix(c, mix(ground.rgb, vec3(1.0), clamp(glow * 0.55 + hot * 0.35 + pool * bend * 0.65, 0.0, 1.0)), bright);
    vec2 k = vec2((uv.x - (cx > 0.5 ? 1.03 : -0.03)) * asp, y - 0.42);
    float side = exp(-dot(k, k) * 3.4) * (0.55 + 0.75 * lit) * calm;
    c = mix(c + ray.rgb * side, mix(c, ray.rgb, clamp(side * 0.9, 0.0, 1.0)), bright);
    c += (hash(gl_FragCoord.xy) - 0.5) * (2.2 / 255.0);
    float d = sd((uv - 0.5) * size, size * 0.5, radius);
    float aa = max(fwidth(d), 0.0001);
    float line = smoothstep(-1.0 - aa, -1.0, d);
    c += vec3(1.0, 0.98, 0.95) * line * mix(0.05, 0.16, pow(1.0 - y, 2.0));
    fragColor = vec4(c, 1.0) * (1.0 - smoothstep(-aa, 0.0, d)) * qt_Opacity;
}
