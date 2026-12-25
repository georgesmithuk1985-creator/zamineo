#version 440
// Every picture in the app: crop, rounded corners, and the views of the packed preview video.
// mode 0 first tile, 1 second tile, 2 matte tile, 3 before/after split, 4 original with the removed part veiled.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float radius;
    float tiles;
    float mode;
    float split;
    float zoom;
    float shade;
    float inset;
    vec2 size;
    vec2 crop;
    vec2 pan;
};
layout(binding = 1) uniform sampler2D src;
float sd(vec2 p, vec2 b, float r) { vec2 q = abs(p) - b + r; return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r; }
vec3 tile(vec2 t, float i) {
    float v = clamp(t.y, inset, 1.0 - inset);
    return texture(src, vec2(t.x, (i + v) / tiles)).rgb;
}
void main() {
    vec2 q = qt_TexCoord0;
    vec2 t = (q - 0.5) / zoom + 0.5 - pan;
    t = (t - 0.5) * crop + 0.5;
    vec3 c;
    if (mode < 0.5) c = tile(t, 0.0);
    else if (mode < 1.5) c = tile(t, 1.0);
    else if (mode < 2.5) c = tile(t, 2.0);
    else if (mode < 3.5) c = q.x < split ? tile(t, 0.0) : tile(t, 1.0);
    else {
        float m = tile(t, 2.0).r;
        vec3 o = tile(t, 0.0);
        vec3 veiled = mix(o, vec3(dot(o, vec3(0.3, 0.6, 0.1))), 0.6) * 0.30 + vec3(0.16, 0.035, 0.03);
        c = mix(veiled, o, smoothstep(0.05, 0.95, m));
    }
    if (t.x < 0.0 || t.x > 1.0 || t.y < 0.0 || t.y > 1.0) c = vec3(0.03);
    c *= 1.0 - shade * smoothstep(0.35, 1.0, q.y);
    float d = sd((q - 0.5) * size, size * 0.5, radius);
    float aa = max(fwidth(d), 0.0001);
    fragColor = vec4(c, 1.0) * (1.0 - smoothstep(-aa, 0.0, d)) * qt_Opacity;
}
