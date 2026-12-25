#version 440
// The room: a wall in the colours of the theme, one key light, one coloured practical, and the layer lines of a 3D print.
// soft = 1 draws the same room out of focus; glass panels sample that version.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float mirror;
    float soft;
    float dpr;
    vec2 res;
    vec4 wallTop;
    vec4 wallLow;
    vec4 glow;
    float bright;
};
float hash(vec2 p) { vec3 q = fract(vec3(p.xyx) * 0.1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
void main() {
    vec2 uv = qt_TexCoord0;
    if (mirror > 0.5) uv.x = 1.0 - uv.x;
    vec2 p = uv * res;
    float asp = res.x / res.y;
    vec3 c = mix(wallTop.rgb, wallLow.rgb, smoothstep(0.0, 1.0, uv.y));
    vec2 k = (uv - vec2(0.60, -0.12)) * vec2(asp * 0.62, 1.25);
    c += mix(vec3(0.030) + wallTop.rgb * 0.42, vec3(0.045), bright) * exp(-dot(k, k) * 1.7);
    vec2 w = (uv - vec2(1.02, 1.06)) * vec2(asp * 0.95, 1.35);
    float near = exp(-dot(w, w) * 2.6);
    c = mix(c + glow.rgb * near, mix(c, glow.rgb, near * 0.75), bright);                    // light is added in a dark room and tints a bright one
    // layer lines
    vec2 d = p - vec2(res.x * 1.02, res.y * 1.10);
    float a = atan(d.y, d.x);
    float r = length(d) * (1.0 + 0.055 * sin(a * 6.0 + 0.6) + 0.018 * sin(a * 15.0));
    float pitch = 22.0;
    float f = abs(fract(r / pitch) - 0.5) * pitch;
    float sharp = 1.0 - smoothstep(0.25, 0.25 + 1.4 / dpr, f);
    float l = mix(sharp, 0.10, soft);
    float fade = exp(-pow(length(d) / (res.y * 0.86), 2.0) * 1.8) * smoothstep(0.0, 0.18, length(d) / res.y);
    c += mix(glow.rgb * 0.66 + vec3(0.012), -(vec3(1.0) - glow.rgb) * 0.34, bright) * l * fade;
    c += (hash(gl_FragCoord.xy) - 0.5) * (1.8 / 255.0) * (1.0 - soft);
    fragColor = vec4(c, 1.0) * qt_Opacity;
}
