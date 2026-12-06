es_add_plugin(zxlice-backstab-parry
    NAME "zxlice backstab and parry"
    OUTPUT "zxlice backstab and parry"
    VERSION 1.1.2
    SOURCES src/main.cpp)

add_executable(zxlice-backstab-parry-test tests/GhostStateTest.cpp)
target_include_directories(zxlice-backstab-parry-test PRIVATE src)
target_compile_options(zxlice-backstab-parry-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
add_custom_command(TARGET zxlice-backstab-parry-test POST_BUILD
    COMMAND zxlice-backstab-parry-test
    VERBATIM)
add_dependencies(zxlice-backstab-parry zxlice-backstab-parry-test)
