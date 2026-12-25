#version 440
layout(location = 0) in vec4 qt_Vertex;
layout(location = 1) in vec2 qt_MultiTexCoord0;
layout(location = 0) out vec2 uv;
layout(location = 1) out vec2 suv;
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
void main() {
    uv = qt_MultiTexCoord0;
    gl_Position = qt_Matrix * qt_Vertex;
    suv = vec2(gl_Position.x, -gl_Position.y) / gl_Position.w * 0.5 + 0.5;
}
