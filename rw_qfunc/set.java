private static boolean setRwQfuncMode(String value) {
    String[] candidateMethods = new String[]{"set", "put", "write", "setValue", "update"};
    for (String methodName : candidateMethods) {
        try {
            Class<?> transferClass = Class.forName("jp.kyocera.internal.clomask.Transfer");
            Method m = transferClass.getMethod(methodName, String.class, String.class);
            m.setAccessible(true);
            m.invoke(null, KEY_RW_QFUNC_MODE, value);
            return true;
        } catch (NoSuchMethodException e) {
            // next candidate
        } catch (Throwable t) {
            return false;
        }
    }
    return false;
}

