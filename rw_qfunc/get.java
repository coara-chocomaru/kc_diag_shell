private static String getRwQfuncMode() {
    try {
        Class<?> transferClass = Class.forName("jp.kyocera.internal.clomask.Transfer");
        Method getMethod = transferClass.getMethod("get", String.class);
        getMethod.setAccessible(true);
        Object result = getMethod.invoke(null, KEY_RW_QFUNC_MODE);
        return result instanceof String ? (String) result : null;
    } catch (Throwable t) {
        return null;
    }
}
