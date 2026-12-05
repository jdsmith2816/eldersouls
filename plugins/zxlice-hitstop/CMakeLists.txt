find_package(unofficial-inih CONFIG REQUIRED)

es_add_plugin(zxlice-hitstop
    NAME "zxlice hitStop"
    OUTPUT "zxlice hitstop"
    VERSION 0.0.0.1
    SOURCES src/main.cpp)
target_link_libraries(zxlice-hitstop PRIVATE unofficial::inih::inireader)

add_executable(zxlice-hitstop-test tests/SpeedStateTest.cpp)
target_include_directories(zxlice-hitstop-test PRIVATE src)
target_compile_options(zxlice-hitstop-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
add_custom_command(TARGET zxlice-hitstop-test POST_BUILD
    COMMAND zxlice-hitstop-test
    VERBATIM)
add_dependencies(zxlice-hitstop zxlice-hitstop-test)
