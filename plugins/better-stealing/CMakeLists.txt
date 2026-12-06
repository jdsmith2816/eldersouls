es_add_plugin(better-stealing NAME "BetterStealing" OUTPUT "BetterStealing" VERSION 1.0.0 SOURCES src/main.cpp)

add_executable(better-stealing-test tests/TagsTest.cpp)
target_include_directories(better-stealing-test PRIVATE src)
target_compile_options(better-stealing-test PRIVATE /W4 /permissive- /utf-8 /EHsc)
add_custom_command(TARGET better-stealing-test POST_BUILD
    COMMAND better-stealing-test
    VERBATIM)
add_dependencies(better-stealing better-stealing-test)
