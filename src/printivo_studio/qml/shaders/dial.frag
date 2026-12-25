#version 440
// Light direction dial: a small lit sphere. angle in radians, 0 = light from above, clockwise.
layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float angle;
    float power;
};
void main() {
    vec2 p = (qt_TexCoord0 - 0.5) * 2.0;
    float r = length(p);
    float aa = fwidth(r);
    float z = sqrt(max(0.0, 1.0 - r * r));
    vec3 n = vec3(p.x, -p.y, z);
    vec3 l = normalize(vec3(sin(angle), cos(angle), 0.55));
    float dif = max(dot(n, l), 0.0);
    vec3 c = vec3(0.085, 0.086, 0.094) + vec3(0.80, 0.52, 0.30) * dif * (0.25 + 0.75 * power);
    c += vec3(1.0, 0.86, 0.70) * pow(max(dot(reflect(-l, n), vec3(0.0, 0.0, 1.0)), 0.0), 26.0) * 0.35 * power;
    fragColor = vec4(c, 1.0) * (1.0 - smoothstep(1.0 - aa * 1.5, 1.0, r)) * qt_Opacity;
}
