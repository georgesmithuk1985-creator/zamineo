#version 440
// One draw call per panel: blurred room + tint + top sheen + one light line on the rim + grain.
layout(location = 0) in vec2 uv;
layout(location = 1) in vec2 suv;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float radius;
    float sheen;
    float edge;
    vec2 size;
    vec4 tint;
    vec4 glow;
};
layout(binding = 1) uniform sampler2D src;
float hash(vec2 p) { vec3 q = fract(vec3(p.xyx) * 0.1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
float sd(vec2 p, vec2 b, float r) { vec2 q = abs(p) - b + r; return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r; }
void main() {
    vec2 p = (uv - 0.5) * size;
    float d = sd(p, size * 0.5, radius);
    float aa = max(fwidth(d), 0.0001);
    float cover = 1.0 - smoothstep(-aa, 0.0, d);
    float t = clamp(1.0 - uv.y, 0.0, 1.0);
    vec3 c = texture(src, clamp(suv, 0.0, 1.0)).rgb * (1.0 - tint.a) + tint.rgb;       // Qt hands over colours already multiplied by their alpha
    c += vec3(1.0) * sheen * exp(-uv.y * size.y / 120.0);
    vec2 g = p - vec2(0.0, size.y * 0.5);
    c += glow.rgb * glow.a * exp(-dot(g, g) / (size.x * size.x * 0.16));
    float line = smoothstep(-1.0 - aa, -1.0, d);
    c += vec3(1.0, 0.985, 0.965) * edge * line * mix(0.34, 1.0, t * t);
    c += vec3(1.0) * edge * 0.20 * smoothstep(-7.0, -1.0, d) * t * t * t;
    c += (hash(gl_FragCoord.xy + 17.0) - 0.5) * (3.0 / 255.0);
    fragColor = vec4(c, 1.0) * cover * qt_Opacity;
}
