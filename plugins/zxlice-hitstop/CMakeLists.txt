find_package(unofficial-inih CONFIG REQUIRED)

es_add_plugin(zxlice-hitstop
    NAME "zxlice hitStop"
    OUTPUT "zxlice hitstop"
    VERSION 0.0.0.1
    SOURCES src/main.cpp)
target_link_libraries(zxlice-hitstop PRIVATE unofficial::inih::inireader)
