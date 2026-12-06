es_add_plugin(gameplay-tweaks NAME "GamePlayTweaks" OUTPUT "GamePlayTweaks" VERSION 1.0.0 SOURCES src/main.cpp)

add_executable(gameplay-tweaks-test tests/NumbersTest.cpp)
target_include_directories(gameplay-tweaks-test PRIVATE src)
target_compile_options(gameplay-tweaks-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
add_custom_command(TARGET gameplay-tweaks-test POST_BUILD
    COMMAND gameplay-tweaks-test
    VERBATIM)
add_dependencies(gameplay-tweaks gameplay-tweaks-test)
